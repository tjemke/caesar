//! Visitor to track statistics about the size of a program/expressions.

use std::{collections::HashMap, fmt, rc::Rc};

use hdrhistogram::Histogram;

use ref_cast::RefCast;

use crate::ast::{
    visit::{walk_expr_ref, walk_stmt, Visitor, VisitorMut},
    Expr, ExprData, ExprKind, RefEqShared, Shared, Stmt,
};

#[derive(Debug)]
pub struct Stats {
    pub num_stmts: u64,
    pub num_exprs: u64,
    pub num_quants: u64,
    depths: Histogram<u64>,
}

impl Stats {
    pub fn depths_summary(&self) -> HistogramSummary {
        HistogramSummary::new(&self.depths)
    }
}

impl Default for Stats {
    fn default() -> Self {
        Self {
            num_stmts: 0,
            num_exprs: 0,
            num_quants: 0,
            depths: Histogram::new(0).unwrap(),
        }
    }
}

impl fmt::Display for Stats {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "[num_stmts={num_stmts} num_exprs={num_exprs} num_quants={num_quants} depths={depths}]",
            num_stmts = self.num_stmts,
            num_exprs = self.num_exprs,
            num_quants = self.num_quants,
            depths = self.depths_summary(),
        )
    }
}

/// A very simple visitor to track statistics.
///
/// Expressions are visited with the read-only [`Visitor`], so collecting
/// statistics does not un-share shared sub-expressions. Statements are not
/// shared and are still visited via [`VisitorMut`]; its `visit_expr` hands the
/// expression over to the read-only walk.
///
/// The statistics count every occurrence of a shared sub-expression, as if
/// the expression was a tree. To avoid walking each occurrence, statistics of
/// shared sub-expressions are computed once and reused.
#[derive(Default)]
pub struct StatsVisitor {
    pub stats: Stats,
    /// Summaries of the expressions currently being visited, innermost last.
    frames: Vec<ExprSummary>,
    /// Summaries of shared expressions.
    shared: HashMap<RefEqShared<ExprData>, Rc<ExprSummary>>,
}

/// Statistics of an expression, counting every occurrence of shared
/// sub-expressions.
#[derive(Default)]
struct ExprSummary {
    num_exprs: u64,
    num_quants: u64,
    /// `leaf_depths[d]` is the number of leaves at depth `d` below the
    /// expression's root.
    leaf_depths: Vec<u64>,
}

impl ExprSummary {
    /// Add the statistics of a child expression.
    fn add_child(&mut self, child: &ExprSummary) {
        self.num_exprs = self.num_exprs.saturating_add(child.num_exprs);
        self.num_quants = self.num_quants.saturating_add(child.num_quants);
        if self.leaf_depths.len() < child.leaf_depths.len() + 1 {
            self.leaf_depths.resize(child.leaf_depths.len() + 1, 0);
        }
        for (depth, count) in child.leaf_depths.iter().enumerate() {
            let entry = &mut self.leaf_depths[depth + 1];
            *entry = entry.saturating_add(*count);
        }
    }
}

impl VisitorMut for StatsVisitor {
    type Err = ();

    fn visit_stmt(&mut self, s: &mut Stmt) -> Result<(), Self::Err> {
        self.stats.num_stmts += 1;
        walk_stmt(self, s)
    }

    fn visit_expr(&mut self, e: &mut Expr) -> Result<(), Self::Err> {
        Visitor::visit_expr(self, e)
    }
}

impl Visitor for StatsVisitor {
    type Err = ();

    fn visit_expr(&mut self, e: &Expr) -> Result<(), Self::Err> {
        let summary = self.summarize(e)?;
        match self.frames.last_mut() {
            Some(parent) => parent.add_child(&summary),
            // a top-level expression: its root is at depth 1.
            None => {
                let stats = &mut self.stats;
                stats.num_exprs = stats.num_exprs.saturating_add(summary.num_exprs);
                stats.num_quants = stats.num_quants.saturating_add(summary.num_quants);
                for (depth, count) in summary.leaf_depths.iter().enumerate() {
                    if *count > 0 {
                        // This only fails if the total count overflows. The
                        // statistics are informational, so ignore that.
                        let _ = stats.depths.record_n(depth as u64 + 1, *count);
                    }
                }
            }
        }
        Ok(())
    }
}

impl StatsVisitor {
    fn summarize(&mut self, e: &Expr) -> Result<Rc<ExprSummary>, ()> {
        let is_shared = Shared::ref_count(e) > 1;
        if is_shared {
            if let Some(summary) = self.shared.get(RefEqShared::ref_cast(e)) {
                return Ok(summary.clone());
            }
        }
        let mut summary = ExprSummary {
            num_exprs: 1,
            ..Default::default()
        };
        match &e.kind {
            ExprKind::Quant(_, _, _, _) => summary.num_quants = 1,
            ExprKind::Var(_) | ExprKind::Lit(_) => summary.leaf_depths = vec![1],
            _ => {}
        }
        self.frames.push(summary);
        let res = walk_expr_ref(self, e);
        let summary = Rc::new(self.frames.pop().unwrap());
        res?;
        if is_shared {
            self.shared
                .insert(RefEqShared::new(e.clone()), summary.clone());
        }
        Ok(summary)
    }
}

/// Stores some bits of information about the distribution of durations in a histogram.
pub struct HistogramSummary {
    pub len: u64,
    pub mean: f64,
    pub low: u64,
    pub high: u64,
    pub stdev: f64,
    pub p50: u64,
    pub p90: u64,
    pub p99: u64,
}

impl HistogramSummary {
    fn new(h: &Histogram<u64>) -> Self {
        HistogramSummary {
            len: h.len(),
            mean: h.mean(),
            low: h.min(),
            high: h.max(),
            stdev: h.stdev(),
            p50: h.value_at_quantile(0.5),
            p90: h.value_at_quantile(0.90),
            p99: h.value_at_quantile(0.99),
        }
    }
}

impl fmt::Display for HistogramSummary {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "[n={len} m={mean:.3} σ={stdev:.3} [{low}, {high}] p50={p50} p90={p90} p99={p99}]",
            len = self.len,
            mean = self.mean,
            low = self.low,
            high = self.high,
            stdev = self.stdev,
            p50 = self.p50,
            p90 = self.p90,
            p99 = self.p99,
        )
    }
}

#[cfg(test)]
mod test {
    use crate::ast::{
        visit::{shared_test::shared_chain, Visitor},
        BinOpKind, Expr, ExprBuilder, ExprKind, QuantOpKind, Span, TyKind,
    };

    use super::{Stats, StatsVisitor};

    fn stats(expr: &Expr) -> String {
        let mut visitor = StatsVisitor::default();
        visitor.visit_expr(expr).unwrap();
        format_stats(&visitor.stats)
    }

    /// Statistics as computed by walking every occurrence of every
    /// sub-expression.
    fn reference_stats(expr: &Expr) -> String {
        fn walk(e: &Expr, depth: u64, stats: &mut Stats) {
            stats.num_exprs += 1;
            match &e.kind {
                ExprKind::Quant(_, _, _, _) => stats.num_quants += 1,
                ExprKind::Var(_) | ExprKind::Lit(_) => stats.depths += depth,
                _ => {}
            }
            struct Children<'a>(Vec<&'a Expr>);
            impl<'a> Children<'a> {
                fn of(e: &'a Expr) -> Self {
                    match &e.kind {
                        ExprKind::Var(_) | ExprKind::Lit(_) => Children(vec![]),
                        ExprKind::Call(_, args) => Children(args.iter().collect()),
                        ExprKind::Ite(a, b, c) => Children(vec![a, b, c]),
                        ExprKind::Binary(_, a, b) | ExprKind::Subst(_, a, b) => {
                            Children(vec![a, b])
                        }
                        ExprKind::Unary(_, a) | ExprKind::Cast(a) => Children(vec![a]),
                        ExprKind::Quant(_, _, ann, body) => Children(
                            ann.triggers
                                .iter()
                                .flat_map(|t| t.terms())
                                .chain([body])
                                .collect(),
                        ),
                    }
                }
            }
            for child in Children::of(e).0 {
                walk(child, depth + 1, stats);
            }
        }
        let mut stats = Stats::default();
        walk(expr, 1, &mut stats);
        format_stats(&stats)
    }

    fn format_stats(stats: &Stats) -> String {
        let depths: Vec<_> = stats
            .depths
            .iter_recorded()
            .map(|v| (v.value_iterated_to(), v.count_at_value()))
            .collect();
        format!("{stats} {depths:?}")
    }

    /// Statistics count every occurrence of a shared expression, as if the
    /// expression was a tree.
    #[test]
    fn test_shared_same_as_reference() {
        let builder = ExprBuilder::new(Span::dummy_span());
        let (x, _, chain) = shared_chain(6);
        let quant = builder.quant(QuantOpKind::Inf, [x], chain.clone());
        let expr = builder.binary(BinOpKind::Add, Some(TyKind::UInt), quant, chain);
        assert_eq!(stats(&expr), reference_stats(&expr));
    }

    /// Statistics of a shared expression that expands to about 2^64 nodes.
    #[test]
    fn test_shared_chain() {
        let (_, _, chain) = shared_chain(64);
        let mut visitor = StatsVisitor::default();
        visitor.visit_expr(&chain).unwrap();
        assert_eq!(visitor.stats.num_exprs, u64::MAX);
    }
}
