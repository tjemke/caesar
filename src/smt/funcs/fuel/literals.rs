use std::{
    collections::{HashMap, HashSet},
    convert::Infallible,
    fmt::{Display, Formatter},
};

use ref_cast::RefCast;
use tracing::info_span;

use crate::{
    ast::{
        visit::{walk_expr_ref, Visitor},
        Expr, ExprData, ExprKind, Ident, RefEqShared,
    },
    smt::SmtCtx,
};

type RefEqExpr = RefEqShared<ExprData>;

/// A set of expressions that are considered literal. Equality is determined by
/// pointer equality of the expressions.
#[derive(Debug, Default, Clone)]
pub struct LiteralExprSet(HashSet<RefEqExpr>);

impl LiteralExprSet {
    pub fn is_literal(&self, expr: &Expr) -> bool {
        self.0.contains(RefEqExpr::ref_cast(expr))
    }

    pub fn insert(&mut self, expr: Expr) -> bool {
        self.0.insert(RefEqExpr::new(expr))
    }

    pub fn remove(&mut self, expr: &Expr) -> bool {
        self.0.remove(RefEqExpr::ref_cast(expr))
    }

    pub fn extend(&mut self, other: impl IntoIterator<Item = Expr>) {
        self.0.extend(other.into_iter().map(RefEqExpr::new));
    }
}

impl Display for LiteralExprSet {
    fn fmt(&self, f: &mut Formatter<'_>) -> std::fmt::Result {
        write!(f, "{{")?;
        for (i, expr) in self.0.iter().enumerate() {
            if i > 0 {
                write!(f, ", ")?;
            }
            write!(f, "{}", expr.as_shared())?;
        }
        write!(f, "}}")
    }
}

/// Collects the maximal literal subexpressions of an expression. An expression
/// is to be considered literal if it is a literal, a known literal variable, or
/// all its children are literal. Maximality is in relation to the expression
/// size. Meaning if an expression is reported as literal, none of its children
/// are reported.
///
/// # Example
/// If `a` is a known literal variable then for the expression `a + 4 * b` this
/// analysis will return only `a + 4`.
///
/// # Shared sub-expressions
/// The expression is only read, never mutated, so shared sub-expressions stay
/// shared and every distinct sub-expression is analysed once. A shared
/// sub-expression can occur both below a literal parent and below a
/// non-literal one. It is then reported if it is maximal in at least one of
/// its occurrences, since the result is keyed by pointer and cannot
/// distinguish occurrences. On expressions without sharing, the result is
/// exactly the set of maximal literal subexpressions.
///
/// # Note
/// Only reporting maximal subexpressions is an optimisation. The resulting
/// literal information is forwarded to the SMT-solver (wrapping them in
/// Lit-marker). Also, wrapping all the intermediate expressions severally
/// degrades solver performance.
#[derive(Debug, Clone)]
pub struct LiteralExprCollector {
    /// The reported (maximal) literal expressions.
    literal_exprs: LiteralExprSet,
    /// Whether an already visited expression is literal (maximal or not).
    visited: HashMap<RefEqExpr, bool>,
    literal_vars: HashSet<Ident>,
    computable_functions: HashSet<Ident>,
}

impl LiteralExprCollector {
    pub fn new(ctx: &SmtCtx<'_>) -> Self {
        Self::with_computable_functions(ctx.computable_functions())
    }

    fn with_computable_functions(computable_functions: impl IntoIterator<Item = Ident>) -> Self {
        Self {
            literal_exprs: LiteralExprSet::default(),
            visited: HashMap::new(),
            literal_vars: HashSet::new(),
            computable_functions: computable_functions.into_iter().collect(),
        }
    }

    /// Whether `expr` is literal. `expr` must have been visited already.
    fn is_literal(&self, expr: &Expr) -> bool {
        self.visited[RefEqExpr::ref_cast(expr)]
    }

    /// Add some variables to the set of literals.
    pub fn add_literal_vars(self, literal_vars: impl IntoIterator<Item = Ident>) -> Self {
        Self {
            literal_vars: literal_vars.into_iter().collect(),
            ..self
        }
    }

    /// Collect literals in this expression using the [Visitor] impl.
    pub fn collect_literals(mut self, expr: &Expr) -> LiteralExprSet {
        if self.literal_vars.is_empty() && self.computable_functions.is_empty() {
            return LiteralExprSet::default();
        }

        let span = info_span!("collect literal expressions");
        let _enter = span.enter();

        self.visit_expr(expr).unwrap();
        // The root has no parent, so it is maximal if it is literal.
        if self.is_literal(expr) {
            self.literal_exprs.insert(expr.clone());
        }
        tracing::trace!(
            analized_expr=%expr,
            literal_vars=?self.literal_vars,
            functions_with_def=?self.computable_functions,
            literal_exprs=%self.literal_exprs,
            "collected literal expressions"
        );
        self.literal_exprs
    }

    /// Whether `expr` is literal, given that its children have been visited.
    fn compute_is_literal(&self, expr: &Expr) -> bool {
        match &expr.kind {
            ExprKind::Var(ident) => self.literal_vars.contains(ident),
            // Function calls with only literal arguments are themselves literal.
            // This is intuitively true but can cause some problems in practice if the function
            // does not actually have a definition.
            // E.g. probCollision() only defined as:
            //     func probCollision(): UReal
            //     axiom collisionProb probCollision() <= 1
            // is trivially always literal but performing any kind of computation with
            // it is hopeless.
            ExprKind::Call(func, args) => {
                self.computable_functions.contains(func)
                    && args.iter().all(|arg| self.is_literal(arg))
            }
            ExprKind::Ite(cond, then, other) => {
                self.is_literal(cond) && self.is_literal(then) && self.is_literal(other)
            }
            ExprKind::Binary(_, lhs, rhs) => self.is_literal(lhs) && self.is_literal(rhs),
            ExprKind::Unary(_, inner_expr) | ExprKind::Cast(inner_expr) => {
                self.is_literal(inner_expr)
            }
            ExprKind::Quant(_, _, _, _) => false,
            ExprKind::Subst(_, _, _) => {
                panic!(
                    "cannot determine literal subexpressions in expressions with substitutions: {expr}"
                );
            }
            ExprKind::Lit(_) => true,
        }
    }

    /// Report the literal children of `expr` that are maximal in this
    /// occurrence, i.e. whose parent `expr` does not subsume them.
    fn report_maximal_children(&mut self, expr: &Expr, expr_is_literal: bool) {
        let children: Vec<&Expr> = match &expr.kind {
            // Do not remove arguments for calls. Otherwise, the computation axiom might
            // not match because we lifted the Lit marker too far.
            // Example: Lit(fac(5) == 125) does not let us compute fib(5)
            //          Lit(fac(Lit(5)) == 125) lets us do this.
            ExprKind::Call(_, args) => args.iter().collect(),
            _ if expr_is_literal => vec![],
            ExprKind::Ite(cond, then, other) => vec![cond, then, other],
            ExprKind::Binary(_, lhs, rhs) => vec![lhs, rhs],
            ExprKind::Unary(_, inner_expr) | ExprKind::Cast(inner_expr) => vec![inner_expr],
            ExprKind::Quant(_, _, ann, body) => ann
                .triggers
                .iter()
                .flat_map(|trigger| trigger.terms())
                .chain([body])
                .collect(),
            ExprKind::Var(_) | ExprKind::Lit(_) | ExprKind::Subst(_, _, _) => vec![],
        };
        for child in children {
            if self.is_literal(child) {
                self.literal_exprs.insert(child.clone());
            }
        }
    }
}

impl Visitor for LiteralExprCollector {
    type Err = Infallible;

    fn visit_expr(&mut self, expr: &Expr) -> Result<(), Self::Err> {
        if self.visited.contains_key(RefEqExpr::ref_cast(expr)) {
            return Ok(());
        }
        walk_expr_ref(self, expr)?; // visit children first
        let is_literal = self.compute_is_literal(expr);
        self.visited
            .insert(RefEqExpr::new(expr.clone()), is_literal);
        self.report_maximal_children(expr, is_literal);
        Ok(())
    }
}

#[cfg(test)]
mod test {
    use super::LiteralExprCollector;
    use crate::ast::{BinOpKind, ExprBuilder, Ident, Span, Symbol, TyKind};

    /// A literal sub-expression shared between a literal and a non-literal
    /// parent is still reported, and visited only once.
    #[test]
    fn shared_subexpression_maximal_in_one_occurrence() {
        let builder = ExprBuilder::new(Span::dummy_span());
        let ident = |name: &str| Ident::with_dummy_span(Symbol::intern(name));
        let (a, b) = (ident("a"), ident("b"));
        let add = |x, y| builder.binary(BinOpKind::Add, Some(TyKind::UInt), x, y);
        let mul = |x, y| builder.binary(BinOpKind::Mul, Some(TyKind::UInt), x, y);

        let shared = add(builder.var_ty(a, TyKind::UInt), builder.uint(1)); // a + 1
        let literal_parent = mul(shared.clone(), builder.uint(2)); // (a + 1) * 2
        let other_parent = add(shared.clone(), builder.var_ty(b, TyKind::UInt)); // (a + 1) + b
        let root = add(literal_parent.clone(), other_parent.clone());

        let collector = LiteralExprCollector::with_computable_functions([]).add_literal_vars([a]);
        let literals = collector.collect_literals(&root);

        assert!(literals.is_literal(&literal_parent));
        assert!(literals.is_literal(&shared));
        assert!(!literals.is_literal(&other_parent));
        assert!(!literals.is_literal(&root));
        assert_eq!(literals.0.len(), 2, "unexpected literals: {literals}");
    }

    /// Without sharing, only the maximal literal sub-expressions are reported.
    #[test]
    fn tree_reports_only_maximal() {
        let builder = ExprBuilder::new(Span::dummy_span());
        let a = Ident::with_dummy_span(Symbol::intern("a"));
        let b = Ident::with_dummy_span(Symbol::intern("b"));
        let add = |x, y| builder.binary(BinOpKind::Add, Some(TyKind::UInt), x, y);

        let literal = add(builder.var_ty(a, TyKind::UInt), builder.uint(4)); // a + 4
        let root = add(literal.clone(), builder.var_ty(b, TyKind::UInt)); // (a + 4) + b

        let collector = LiteralExprCollector::with_computable_functions([]).add_literal_vars([a]);
        let literals = collector.collect_literals(&root);

        assert!(literals.is_literal(&literal));
        assert_eq!(literals.0.len(), 1, "unexpected literals: {literals}");
    }
}
