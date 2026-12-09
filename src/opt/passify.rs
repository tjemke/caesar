use std::{cell::RefCell, fmt, rc::Rc};

use indexmap::IndexMap;
use itertools::Itertools;

use crate::{
    ast::{
        diagnostic::{Span, SpanVariant},
        stmt::{Direction, Stmt, StmtKind},
        visit::{walk_stmt, VisitorMut},
        BinOpKind, Block, DeclKind, Expr, ExprBuilder, ExprData, ExprKind, Ident, Shared, Spanned,
        TyKind, UnOpKind, VarKind,
    },
    driver::commands::options::{PassifyChoice, PassifyConfig},
    intrinsic::{
        distributions::{Dist, DistributionProc},
        ProcIntrin,
    },
    proof_rules::ident_to_expr,
    tyctx::TyCtx,
};

/// The kinds of statements that passification may leave out (see
/// [`PassifyConfig`]).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum PassifyReason {
    Distribution,
    Call,
    List,
    OppositeChoice,
    OppositeAssume,
}

impl fmt::Display for PassifyReason {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            PassifyReason::Distribution => "assignment of a random value",
            PassifyReason::Call => "assignment of a function call",
            PassifyReason::List => "assignment to a list variable",
            PassifyReason::OppositeChoice => "nondeterministic choice in the opposite direction",
            PassifyReason::OppositeAssume => "assumption in the opposite direction",
        })
    }
}

#[derive(Debug)]
pub enum PassifyError {
    /// The statement at `span` made passification give up on the whole task.
    GaveUp { span: Span, reason: PassifyReason },
}

/// Statements that were kept unpassified, by reason: count and first
/// occurrence.
pub type KeptStatements = IndexMap<PassifyReason, (usize, Span)>;

#[derive(Clone)]
pub struct Passify<'tcx> {
    tcx: &'tcx TyCtx,
    direction: Direction,
    substitutions: IndexMap<Ident, Ident>,
    config: PassifyConfig,
    stop_passifying_idents: bool,
    /// Shared between the clones made for branches.
    kept: Rc<RefCell<KeptStatements>>,
}

impl<'tcx> Passify<'tcx> {
    pub fn new(tcx: &'tcx TyCtx, direction: Direction, config: PassifyConfig) -> Self {
        let substitutions = IndexMap::new();
        Passify {
            tcx,
            direction,
            substitutions,
            config,
            stop_passifying_idents: false,
            kept: Rc::new(RefCell::new(IndexMap::new())),
        }
    }

    /// The statements that were kept unpassified so far.
    pub fn kept(&self) -> KeptStatements {
        self.kept.borrow().clone()
    }

    fn record_kept(&self, reason: PassifyReason, span: Span) {
        self.kept
            .borrow_mut()
            .entry(reason)
            .and_modify(|(count, _)| *count += 1)
            .or_insert((1, span));
    }

    /// Apply `choice` to a statement of kind `reason`: `Err` to give up on the
    /// task, `Ok(true)` if the statement is to be kept, `Ok(false)` if it is to
    /// be passified.
    fn keep(
        &self,
        choice: PassifyChoice,
        reason: PassifyReason,
        span: Span,
    ) -> Result<bool, PassifyError> {
        match choice {
            PassifyChoice::Abort => Err(PassifyError::GaveUp { span, reason }),
            PassifyChoice::Keep => {
                self.record_kept(reason, span);
                Ok(true)
            }
            PassifyChoice::Passify => Ok(false),
        }
    }

    /// `lhs = rhs` without passification: a plain assignment to the current
    /// copy of `lhs`, with the current copies substituted into `rhs`.
    fn kept_assign(&self, span: Span, lhs: Ident, rhs: &Expr) -> Stmt {
        let rhs = self.substitute_in_expr(rhs.clone(), span);
        let lhs = *self.substitutions.get(&lhs).unwrap_or(&lhs);
        Spanned::new(span, StmtKind::Assign(vec![lhs], rhs))
    }

    fn passify_identifier(&mut self, ident: Ident, span: Span) -> Ident {
        // assert!(!self.stop_passifying_idents);
        let passified = self.tcx.clone_var(ident, span, VarKind::Subst);
        self.substitutions.insert(ident, passified);
        passified
    }

    fn substitute_in_expr(&self, expr: Expr, span: Span) -> Expr {
        self.filtered_substitute_in_expr(expr, span, |_| true)
    }

    fn filtered_substitute_in_expr<F>(&self, expr: Expr, span: Span, filter_idents: F) -> Expr
    where
        F: Fn(Ident) -> bool,
    {
        let builder = ExprBuilder::new(span);
        builder.subst(
            expr,
            self.substitutions
                .iter()
                .filter(|(k, _)| filter_idents(**k))
                .map(|(k, v)| (*k, ident_to_expr(self.tcx, span, *v))),
        )
    }

    fn build_havoc_assume(
        &mut self,
        span: Span,
        assume_lhs: Ident,
        assume_rhs: &Expr,
    ) -> [Spanned<StmtKind>; 3] {
        let expr_builder = ExprBuilder::new(span);
        let passified_equals_expr = expr_builder.binary(
            if self.direction == Direction::Up {
                BinOpKind::Ne
            } else {
                BinOpKind::Eq
            },
            Some(TyKind::Bool),
            ident_to_expr(self.tcx, span, assume_lhs),
            assume_rhs.clone(),
        );
        let embedded_passified_equals_expr = expr_builder.unary(
            UnOpKind::Embed,
            Some(self.tcx.spec_ty().clone()),
            passified_equals_expr,
        );

        let decl = self.tcx.get(assume_lhs).unwrap();
        let var_decl_lhs = match decl.as_ref() {
            DeclKind::VarDecl(var_decl) => var_decl,
            _ => panic!("expected variable declaration"),
        };
        [
            Spanned::new(span, StmtKind::Var(var_decl_lhs.clone(), None)),
            Spanned::new(span, StmtKind::Havoc(self.direction, vec![assume_lhs])),
            Spanned::new(
                span,
                StmtKind::Assume(self.direction, embedded_passified_equals_expr),
            ),
        ]
    }

    fn passified_stmt(&mut self, span: Span, lhs: Ident, rhs: &Expr) -> Stmt {
        if self.stop_passifying_idents {
            self.kept_assign(span, lhs, rhs)
        } else {
            let passified_rhs = &self.substitute_in_expr(rhs.to_owned(), span);
            let passified_ident = self.passify_identifier(lhs, span);
            let havoc_assume = self.build_havoc_assume(span, passified_ident, passified_rhs);
            Spanned::new(span, StmtKind::Seq(havoc_assume.to_vec()))
        }
    }

    /// `assign_to = dist(args)` as an `if ⊕` with one branch per outcome `(p,
    /// v)` of the distribution: `weigh p; havoc assign_to; assume ?(assign_to
    /// == v)`. Works for every [`DistributionProc`], since all of them have
    /// finitely many outcomes.
    fn encode_intrinsic_proc(
        &mut self,
        assign_to: Ident,
        span: Span,
        proc: Rc<DistributionProc>,
        args: &[Expr],
    ) -> Block {
        let span = span.variant(SpanVariant::Passify);
        let expr_builder = ExprBuilder::new(span);
        let Dist(outcomes) = (proc.apply)(args, expr_builder);
        let branches: Vec<Block> = outcomes
            .into_iter()
            .map(|(probability, value)| {
                let probability = self.substitute_in_expr(probability, span);
                let value = &self.substitute_in_expr(value, span);
                let [_, havoc, assume] = self.build_havoc_assume(span, assign_to, value);
                Spanned::new(
                    span,
                    vec![
                        Spanned::new(span, StmtKind::Weigh(probability)),
                        havoc,
                        assume,
                    ],
                )
            })
            .collect();
        let folded: Option<Spanned<Vec<Spanned<StmtKind>>>> =
            branches.into_iter().reduce(|acc, new_branch| {
                Spanned::new(
                    span,
                    vec![Spanned::new(span, StmtKind::Additive(acc, new_branch))],
                )
            });
        folded.expect("each distribution should have at least one outcome")
    }

    /// `ident = proc(args)` for a built-in distribution `proc`.
    fn encode_distribution(
        &mut self,
        span: Span,
        ident: Ident,
        call_ident: Ident,
        args: &[Expr],
        ty: Option<TyKind>,
        proc: Rc<dyn ProcIntrin>,
    ) -> Result<Stmt, PassifyError> {
        let passify = !self.keep(self.config.dists, PassifyReason::Distribution, span)?;
        let args = args
            .iter()
            .map(|arg| match arg.kind {
                ExprKind::Lit(_) => arg.clone(),
                _ => self.substitute_in_expr(arg.clone(), span),
            })
            .collect_vec();
        let dist_proc = proc.as_any_rc().downcast::<DistributionProc>().ok();
        let passified_ident = self.passify_identifier(ident, span);
        match dist_proc {
            // Below a kept opposite-direction assumption, a havoc would leave a
            // quantifier that qelim cannot remove, so keep the assignment.
            Some(dist_proc) if passify && !self.stop_passifying_idents => {
                let block = self.encode_intrinsic_proc(passified_ident, span, dist_proc, &args);
                Ok(Spanned::new(span, StmtKind::Seq(block.node)))
            }
            _ => {
                if passify {
                    self.record_kept(PassifyReason::Distribution, span);
                }
                let new_rhs = Shared::new(ExprData {
                    kind: ExprKind::Call(call_ident, args),
                    ty,
                    span,
                });
                Ok(Spanned::new(
                    span,
                    StmtKind::Assign(vec![passified_ident], new_rhs),
                ))
            }
        }
    }

    // Builds a passified version of the assignment if possible.
    fn encode_assign(
        &mut self,
        span: Span,
        ident: Ident,
        expr: &Expr,
    ) -> Result<Stmt, PassifyError> {
        let kept_span = span.variant(SpanVariant::Passify);
        let is_list = match self.tcx.get_var_ty(ident) {
            Some(TyKind::List(..)) => true,
            Some(..) => false,
            None => panic!(),
        };
        if is_list && self.keep(self.config.lists, PassifyReason::List, span)? {
            return Ok(self.kept_assign(kept_span, ident, expr));
        }
        if let ExprKind::Call(call_ident, args) = &expr.kind {
            match self
                .tcx
                .get(*call_ident)
                .expect("whatever this called needs to have been registered")
                .as_ref()
            {
                DeclKind::FuncIntrin(_) | DeclKind::FuncDecl(..) => {
                    if self.keep(self.config.calls, PassifyReason::Call, span)? {
                        return Ok(self.kept_assign(kept_span, ident, expr));
                    }
                    // passified below like any other expression
                }
                DeclKind::ProcIntrin(proc) => {
                    return self.encode_distribution(
                        span,
                        ident,
                        *call_ident,
                        args,
                        expr.ty.clone(),
                        proc.clone(),
                    );
                }
                decl_kind => {
                    unreachable!(
                        "Everything but intrinsics should have been desugared, got a {:?}",
                        decl_kind
                    )
                }
            }
        }

        let span = span.variant(SpanVariant::Passify);
        Ok(self.passified_stmt(span, ident, expr))
    }

    fn visit_branching_stmt(
        &mut self,
        enclosing_span: Span,
        branch_a: &mut Block,
        branch_b: &mut Block,
    ) -> Result<(), <Passify<'tcx> as VisitorMut>::Err> {
        // TODO revisit which span I use where
        let mut pass_branch_a = self.clone();
        // println!("branch_a:\n{}", branch_a);
        pass_branch_a.visit_block(branch_a)?;
        // println!("branch_a:\n{}", branch_a);
        // println!("{:?}", pass_branch_a.substitutions);
        let mut pass_branch_b = self.clone();
        pass_branch_b.visit_block(branch_b)?;

        // find the vars that were freshly passified inside the two branches
        let substitution_diff = (pass_branch_a.substitutions.keys())
            .chain(pass_branch_b.substitutions.keys())
            .unique()
            .filter(|k| pass_branch_a.substitutions.get(*k) != pass_branch_b.substitutions.get(*k))
            .copied()
            .collect_vec();

        // If either branch passed an opposite-direction assume, everything after this
        // branching statement is below that assume in the vc as well.
        let stopped_in_a_branch =
            pass_branch_a.stop_passifying_idents || pass_branch_b.stop_passifying_idents;

        // create passified variables to join the branch vars with
        for differing_var in &substitution_diff {
            self.passify_identifier(differing_var.clone(), enclosing_span);
        }
        for (branch, mut pass_branch) in [(branch_a, pass_branch_a), (branch_b, pass_branch_b)] {
            let branch_span = branch.span.variant(SpanVariant::Passify);
            let joining_blocks = substitution_diff
                .iter()
                .flat_map(|differing_ident| {
                    let ident_in_branch = pass_branch
                        .substitutions
                        .get(differing_ident)
                        .copied()
                        .unwrap_or(*differing_ident);
                    let passified = *(self.substitutions.get(differing_ident))
                        .expect("these should be preassigned from the loop above");
                    let rhs = ident_to_expr(pass_branch.tcx, branch_span, ident_in_branch);
                    if pass_branch.stop_passifying_idents {
                        // A havoc here would sit below the opposite-direction assume in the vc,
                        // where qelim cannot remove its quantifier, so join with a plain assignment.
                        vec![Spanned::new(
                            branch_span,
                            StmtKind::Assign(vec![passified], rhs),
                        )]
                    } else {
                        pass_branch
                            .build_havoc_assume(branch_span, passified, &rhs)
                            .to_vec()
                    }
                })
                .collect_vec();
            branch
                .node
                .push(Spanned::new(branch_span, StmtKind::Seq(joining_blocks)));
        }
        self.stop_passifying_idents |= stopped_in_a_branch;
        Ok(())
    }
}

impl<'tcx> VisitorMut for Passify<'tcx> {
    type Err = PassifyError;

    fn visit_stmt(&mut self, s: &mut Stmt) -> Result<(), Self::Err> {
        if !matches!(
            s.node,
            StmtKind::Demonic(..)
                | StmtKind::Angelic(..)
                | StmtKind::If(..)
                | StmtKind::Additive(..)
        ) {
            walk_stmt(self, s)?;
        }
        match &mut s.node {
            StmtKind::Assign(idents, expr) => {
                let [ident] = idents.as_slice() else {
                    unreachable!("SpecCall desugaring should have removed all tuple lhses");
                };
                let encoded = self.encode_assign(s.span, *ident, expr)?;
                s.node = encoded.node;
                s.span = encoded.span
            }
            StmtKind::Var(_, None) => {}
            StmtKind::Var(decl_ref, Some(initialization)) => {
                let block = {
                    let declaration = decl_ref.borrow();
                    self.encode_assign(s.span, declaration.name, initialization)?
                };
                s.node = block.node;
                s.span = block.span;
            }
            StmtKind::Angelic(..) | StmtKind::Demonic(..) => {
                let (nondet_direction, branch_a, branch_b) = match &mut s.node {
                    StmtKind::Angelic(ref mut a, ref mut b) => (Direction::Up, a, b),
                    StmtKind::Demonic(ref mut a, ref mut b) => (Direction::Down, a, b),
                    _ => unreachable!(),
                };
                if nondet_direction != self.direction
                    && self.keep(
                        self.config.opposite_choice,
                        PassifyReason::OppositeChoice,
                        s.span,
                    )?
                {
                    self.stop_passifying_idents = true;
                }
                self.visit_branching_stmt(
                    s.span.variant(SpanVariant::Passify),
                    branch_a,
                    branch_b,
                )?;
            }
            StmtKind::Additive(branch_a, branch_b) => {
                self.visit_branching_stmt(s.span, branch_a, branch_b)?;
                s.node = StmtKind::Additive(branch_a.to_owned(), branch_b.to_owned());
            }
            StmtKind::If(expr, branch_a, branch_b) => {
                let passified_condition =
                    self.substitute_in_expr(expr.clone(), s.span.variant(SpanVariant::Passify));
                self.visit_branching_stmt(s.span, branch_a, branch_b)?;
                s.node = StmtKind::If(
                    passified_condition,
                    branch_a.to_owned(),
                    branch_b.to_owned(),
                );
            }
            StmtKind::Assert(direction, expr) => {
                s.node = StmtKind::Assert(
                    *direction,
                    self.substitute_in_expr(expr.clone(), s.span.variant(SpanVariant::Passify)),
                )
            }
            StmtKind::Assume(direction, expr) => {
                if self.direction != *direction
                    && !self.stop_passifying_idents
                    && self.keep(
                        self.config.opposite_assume,
                        PassifyReason::OppositeAssume,
                        s.span,
                    )?
                {
                    self.stop_passifying_idents = true;
                }
                s.node = StmtKind::Assume(
                    *direction,
                    self.substitute_in_expr(expr.clone(), s.span.variant(SpanVariant::Passify)),
                );
            }
            StmtKind::Havoc(direction, idents) => {
                s.node = StmtKind::Havoc(
                    *direction,
                    idents
                        .clone()
                        .iter()
                        .map(|ident| *self.substitutions.get(ident).unwrap_or(ident))
                        .collect(),
                )
            }
            StmtKind::Tick(expr) => {
                s.node = StmtKind::Tick(
                    self.substitute_in_expr(expr.clone(), s.span.variant(SpanVariant::Passify)),
                )
            }
            StmtKind::Compare(direction, expr) => {
                s.node = StmtKind::Compare(
                    *direction,
                    self.substitute_in_expr(expr.to_owned(), s.span.variant(SpanVariant::Passify)),
                )
            }
            StmtKind::Weigh(expr) => {
                s.node = StmtKind::Weigh(
                    self.substitute_in_expr(expr.to_owned(), s.span.variant(SpanVariant::Passify)),
                )
            }
            StmtKind::While(..) => {
                // This should already have been desugared through a proof rule. If it still occurs,
                // vcgen will spit out a diagnostic later on, so we allow it to just pass through.
            }
            _ => {}
        };
        Ok(())
    }
}

// return sone Span:variant(SpanVariant::Passify)
