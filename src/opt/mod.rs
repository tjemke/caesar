//! This module groups various optimizations used during verification.
//!
//! The [`unfolder`] uses incremental SAT checks to unfold an expression lazily.
//! This is useful for expressions produced by the [`crate::vc`] module, which
//! contain heavy sharing and where large parts of the expression can be
//! optimized to a constant (e.g. `0`).
//!
//! The quantifier elimination pass ([`qelim`]) removes quantifiers from
//! expressions, producing equi-valid expressions.
//!
//! The module [`relational`] implements a simple visitor that reduces Gödel
//! algebra operators used in comparisons to simpler Boolean expressions.

use crate::ast::{
    visit::{walk_expr, SharedRewriteCache, VisitorMut},
    Expr, ExprKind, UnOpKind,
};

pub mod boolify;
pub mod constfold;
#[cfg(test)]
mod fuzz_test;
pub mod passify;
pub mod qelim;
pub mod relational;
pub mod unfolder;

/// This "optimization" removes all parentheses. This makes matching easier in
/// the real optimizations.
///
/// Shared expressions are rewritten once and stay shared.
#[derive(Default)]
pub struct RemoveParens {
    cache: SharedRewriteCache,
}

impl VisitorMut for RemoveParens {
    type Err = ();

    fn visit_expr(&mut self, e: &mut Expr) -> Result<(), Self::Err> {
        let Some(pending) = self.cache.start(e) else {
            return Ok(());
        };
        match &mut e.kind {
            ExprKind::Unary(un_op, operand) if un_op.node == UnOpKind::Parens => {
                self.visit_expr(operand)?;
                *e = operand.clone();
            }
            _ => walk_expr(self, e)?,
        }
        self.cache.finish(pending, e);
        Ok(())
    }
}

#[cfg(test)]
mod test {
    use crate::ast::{
        visit::{
            shared_test::{any_distinct_node, num_distinct_nodes, shared_chain},
            VisitorMut,
        },
        BinOpKind, ExprBuilder, ExprKind, Shared, Span, TyKind, UnOpKind,
    };

    use super::RemoveParens;

    /// Parentheses are removed everywhere, and shared expressions stay shared.
    #[test]
    fn test_remove_parens_shared() {
        let builder = ExprBuilder::new(Span::dummy_span());
        let parens = |e| builder.unary(UnOpKind::Parens, Some(TyKind::UInt), e);
        let (_, _, chain) = shared_chain(20);
        let shared = parens(parens(chain));
        let mut expr = builder.binary(
            BinOpKind::Add,
            Some(TyKind::UInt),
            parens(shared.clone()),
            shared,
        );
        let before = num_distinct_nodes(&expr);
        RemoveParens::default().visit_expr(&mut expr).unwrap();
        assert!(num_distinct_nodes(&expr) <= 2 * before);
        assert!(!any_distinct_node(&expr, |e| matches!(
            &e.kind,
            ExprKind::Unary(op, _) if op.node == UnOpKind::Parens
        )));
        let ExprKind::Binary(_, lhs, rhs) = &expr.kind else {
            panic!("expected a binary expression: {expr}");
        };
        assert_eq!(Shared::as_ptr(lhs), Shared::as_ptr(rhs));
    }
}
