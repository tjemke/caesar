//! Variable substitution.
//!
//! The [`Subst`] structure implements a [`VisitorMut`] which applies the
//! substitutions in a naive way recursively. An alternative implementation that
//! is much smarter about which pieces of expressions to expand can be found in
//! [`crate::opt::unfolder`].

use std::ops::DerefMut;

use tracing::instrument;

use crate::{
    ast::{
        util::VariableCollector,
        visit::{walk_expr, SharedRewriteCache, VisitorMut},
        Expr, ExprBuilder, ExprKind, Ident, QuantVar, Span, SpanVariant, VarKind,
    },
    resource_limits::{LimitError, LimitsRef},
    tyctx::TyCtx,
};

/// A stack frame of substitutions.
///
/// This structure uses immutable data structures, so it is cheap to clone.
#[derive(Default, Clone)]
struct SubstFrame {
    substs: im_rc::HashMap<Ident, Expr>,
    free_vars: im_rc::HashSet<Ident>,
}

/// A structure to apply variable substitutions in expressions.
pub struct Subst<'a> {
    tcx: &'a TyCtx,
    cur: SubstFrame,
    stack: Vec<SubstFrame>,
    pub limits_ref: LimitsRef,
    /// Results of [`VisitorMut::visit_expr`] on shared expressions, valid
    /// while no substitution is active (see [`Self::visit_expr`]).
    cache: SharedRewriteCache,
}

impl<'a> Subst<'a> {
    /// Create a new empty instance.
    pub fn new(tcx: &'a TyCtx, limits_ref: &LimitsRef) -> Self {
        Subst {
            tcx,
            cur: SubstFrame::default(),
            stack: Vec::new(),
            limits_ref: limits_ref.clone(),
            cache: SharedRewriteCache::default(),
        }
    }

    /// Push the stack and add a substitution.
    pub fn push_subst(&mut self, ident: Ident, expr: Expr) {
        self.stack.push(self.cur.clone());
        self.cur
            .free_vars
            .extend(VariableCollector::from_expr(&expr).used_variables);
        self.cur.substs.insert(ident, expr);
    }

    /// Push the stack and handle quantified variables.
    ///
    /// This function removes all given variables from the substitutions. If a
    /// variable is contained in the free variables of the current substitution,
    /// then we create a "shadow" variable that is used instead of the original
    /// variable to avoid name clashes.
    pub fn push_quant(&mut self, span: Span, vars: &mut [QuantVar], tcx: &TyCtx) {
        self.stack.push(self.cur.clone());
        for var in vars {
            let ident = var.name();
            self.cur.substs.remove(&ident);

            // TODO: we never remove a variable from the set of free variables
            // in the substitutions. This is sound because we might shadow too
            // many variables this way, but never too few.

            // if the variable is contained in the free variables of this
            // substitution, then shadow it: rename the variable and replace all
            // occurrences of the original variable with the new one.
            if self.cur.free_vars.contains(&ident) {
                tracing::trace!(ident=?ident, "shadowing quantified variable");

                let new_span = span.variant(SpanVariant::Subst);
                let new_ident = tcx.clone_var(ident, new_span, VarKind::Subst);
                let builder = ExprBuilder::new(new_ident.span);
                let new_expr = builder.var(new_ident, tcx);

                // shadow the variable
                *var = QuantVar::Shadow(new_ident);

                // substitute original variable with the shadow variable
                self.cur.substs.insert(ident, new_expr);
            }
        }
    }

    /// Pop the stack.
    pub fn pop(&mut self) {
        self.cur = self.stack.pop().expect("more calls to pop than push!");
    }

    /// Lookup a variable in the current frame of substitutions.
    pub fn lookup_var(&self, ident: Ident) -> Option<&Expr> {
        self.cur.substs.get(&ident)
    }
}

impl<'a> VisitorMut for Subst<'a> {
    type Err = LimitError;

    fn visit_expr(&mut self, e: &mut Expr) -> Result<(), Self::Err> {
        self.limits_ref.check_limits()?;

        // Without active substitutions (and thus no variables that would need
        // to be shadowed), the result only depends on `e`. This is always the
        // case at the top level, e.g. after unfolding.
        if self.cur.substs.is_empty() && self.cur.free_vars.is_empty() {
            let Some(pending) = self.cache.start(e) else {
                return Ok(());
            };
            self.visit_expr_uncached(e)?;
            self.cache.finish(pending, e);
            return Ok(());
        }
        self.visit_expr_uncached(e)
    }
}

impl Subst<'_> {
    fn visit_expr_uncached(&mut self, e: &mut Expr) -> Result<(), LimitError> {
        let span = e.span;
        match &mut e.deref_mut().kind {
            ExprKind::Var(ident) => {
                match self.lookup_var(*ident) {
                    Some(subst) => *e = subst.clone(),
                    None => (), // self.push_quant(span, &[ident], self.tcx),
                }
                Ok(())
            }
            ExprKind::Quant(_, ref mut vars, _, ref mut expr) => {
                self.push_quant(span, vars, self.tcx);
                self.visit_expr(expr)?;
                self.pop();
                Ok(())
            }
            ExprKind::Subst(ident, subst, expr) => {
                self.visit_expr(subst)?;
                self.push_subst(*ident, subst.clone());
                self.visit_expr(expr)?;
                self.pop();
                *e = expr.clone(); // TODO: this is an unnecessary clone
                Ok(())
            }
            _ => walk_expr(self, e),
        }
    }
}

/// Apply the [`crate::ast::expr::ExprKind::Subst`] inside the given expression
/// so that it doesn't contain any substitutions anymore.
///
/// As said in the module description [`crate::vc::subst`], this is the "strict"
/// and simpler version of the [`crate::opt::unfolder`].
#[instrument(skip_all)]
pub fn apply_subst(tcx: &TyCtx, e: &mut Expr, limits_ref: &LimitsRef) -> Result<(), LimitError> {
    let mut subst = Subst::new(tcx, limits_ref);
    subst.visit_expr(e)
}

#[cfg(test)]
mod test {
    use crate::{
        ast::{
            visit::shared_test::{num_distinct_nodes, shared_chain},
            BinOpKind, ExprBuilder, Span, TyKind,
        },
        resource_limits::LimitsRef,
        tyctx::TyCtx,
    };

    use super::apply_subst;

    /// Applying substitutions to a shared expression keeps it shared.
    #[test]
    fn test_apply_subst_keeps_sharing() {
        let tcx = TyCtx::new(TyKind::EUReal);
        let limits_ref = LimitsRef::new(None, None);
        let (_, _, mut expr) = shared_chain(20);
        let before = num_distinct_nodes(&expr);
        apply_subst(&tcx, &mut expr, &limits_ref).unwrap();
        assert!(num_distinct_nodes(&expr) <= 2 * before);
    }

    /// A shared expression is rewritten differently below and outside of a
    /// substitution.
    #[test]
    fn test_apply_subst_shared_in_different_contexts() {
        let tcx = TyCtx::new(TyKind::EUReal);
        let limits_ref = LimitsRef::new(None, None);
        let builder = ExprBuilder::new(Span::dummy_span());
        let (x, y, shared) = shared_chain(1); // (x + y) + ((x + y) + 1)
        let substituted = builder.subst(shared.clone(), [(x, builder.var_ty(y, TyKind::UInt))]);
        let mut expr = builder.binary(BinOpKind::Add, Some(TyKind::UInt), shared, substituted);
        apply_subst(&tcx, &mut expr, &limits_ref).unwrap();
        assert_eq!(
            expr.to_string(),
            "(((x + y) + ((x + y) + 1)) + ((y + y) + ((y + y) + 1)))"
        );
    }
}
