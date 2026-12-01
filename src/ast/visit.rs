use std::{collections::HashMap, ops::DerefMut};

use ref_cast::RefCast;

use super::{
    AxiomDecl, Block, DeclKind, DeclRef, DomainDecl, DomainSpec, Expr, ExprData, ExprKind,
    FuncDecl, Ident, Param, ProcDecl, ProcSpec, QuantAnn, QuantVar, RefEqShared, Shared, Stmt,
    StmtKind, TyKind, VarDecl,
};

pub trait VisitorMut: Sized {
    type Err;

    fn visit_decls(&mut self, decls: &mut Vec<DeclKind>) -> Result<(), Self::Err> {
        for d in decls {
            self.visit_decl(d)?;
        }
        Ok(())
    }

    fn visit_decl(&mut self, decl: &mut DeclKind) -> Result<(), Self::Err> {
        match decl {
            DeclKind::VarDecl(var_decl) => self.visit_var_decl(var_decl),
            DeclKind::ProcDecl(proc) => self.visit_proc(proc),
            DeclKind::DomainDecl(domain) => self.visit_domain(domain),
            DeclKind::FuncDecl(func) => self.visit_func(func),
            DeclKind::AxiomDecl(axiom) => self.visit_axiom(axiom),
            DeclKind::ProcIntrin(_) | DeclKind::FuncIntrin(_) | DeclKind::AnnotationDecl(_) => {
                Ok(())
            }
            DeclKind::LabelDecl(ref mut ident) => self.visit_ident(ident),
        }
    }

    fn visit_var_decl(&mut self, var_ref: &mut DeclRef<VarDecl>) -> Result<(), Self::Err> {
        let mut var_decl = var_ref.borrow_mut();
        self.visit_ident(&mut var_decl.name)?;
        self.visit_ty(&mut var_decl.ty)?;
        Ok(())
    }

    fn visit_proc(&mut self, proc_ref: &mut DeclRef<ProcDecl>) -> Result<(), Self::Err> {
        walk_proc(self, proc_ref)
    }

    fn visit_domain(&mut self, domain_ref: &mut DeclRef<DomainDecl>) -> Result<(), Self::Err> {
        walk_domain(self, &mut domain_ref.borrow_mut())
    }

    fn visit_func(&mut self, func_ref: &mut DeclRef<FuncDecl>) -> Result<(), Self::Err> {
        walk_func(self, func_ref)
    }

    fn visit_axiom(&mut self, axiom_ref: &mut DeclRef<AxiomDecl>) -> Result<(), Self::Err> {
        let mut axiom_decl = axiom_ref.borrow_mut();
        self.visit_ident(&mut axiom_decl.name)?;
        self.visit_expr(&mut axiom_decl.axiom)
    }

    fn visit_stmts(&mut self, stmts: &mut Vec<Stmt>) -> Result<(), Self::Err> {
        for s in stmts {
            self.visit_stmt(s)?;
        }
        Ok(())
    }

    fn visit_block(&mut self, block: &mut Block) -> Result<(), Self::Err> {
        self.visit_stmts(&mut block.node)
    }

    fn visit_stmt(&mut self, s: &mut Stmt) -> Result<(), Self::Err> {
        walk_stmt(self, s)
    }

    fn visit_ty(&mut self, ty: &mut TyKind) -> Result<(), Self::Err> {
        walk_ty(self, ty)
    }

    fn visit_expr(&mut self, e: &mut Expr) -> Result<(), Self::Err> {
        walk_expr(self, e)
    }

    fn visit_exprs(&mut self, es: &mut [Expr]) -> Result<(), Self::Err> {
        for e in es {
            self.visit_expr(e)?;
        }
        Ok(())
    }

    fn visit_ident(&mut self, _ident: &mut Ident) -> Result<(), Self::Err> {
        Ok(())
    }
}

pub fn walk_proc<V: VisitorMut>(
    visitor: &mut V,
    proc_ref: &mut DeclRef<ProcDecl>,
) -> Result<(), V::Err> {
    let mut proc = proc_ref.borrow_mut();
    visitor.visit_ident(&mut proc.name)?;
    for param in proc.params_iter_mut() {
        walk_param(visitor, param)?;
    }
    for spec in &mut proc.spec {
        walk_proc_spec(visitor, spec)?;
    }
    drop(proc);
    let proc = proc_ref.borrow(); // only take a shared reference to the declaration now
    let mut body = proc.body.borrow_mut();
    if let Some(ref mut block) = &mut *body {
        visitor.visit_block(block)?;
    }
    Ok(())
}

pub fn walk_param<V: VisitorMut>(visitor: &mut V, param: &mut Param) -> Result<(), V::Err> {
    visitor.visit_ident(&mut param.name)?;
    visitor.visit_ty(&mut param.ty)?;
    Ok(())
}

pub fn walk_proc_spec<V: VisitorMut>(visitor: &mut V, spec: &mut ProcSpec) -> Result<(), V::Err> {
    match spec {
        ProcSpec::Requires(ref mut expr) => visitor.visit_expr(expr)?,
        ProcSpec::Ensures(ref mut expr) => visitor.visit_expr(expr)?,
    }
    Ok(())
}

pub fn walk_domain<V: VisitorMut>(visitor: &mut V, domain: &mut DomainDecl) -> Result<(), V::Err> {
    visitor.visit_ident(&mut domain.name)?;
    for spec in &mut domain.body {
        match spec {
            DomainSpec::Function(func) => visitor.visit_func(func)?,
            DomainSpec::Axiom(axiom_ref) => {
                let mut axiom = axiom_ref.borrow_mut();
                visitor.visit_ident(&mut axiom.name)?;
                visitor.visit_expr(&mut axiom.axiom)?;
            }
        }
    }
    Ok(())
}

pub fn walk_func<V: VisitorMut>(
    visitor: &mut V,
    func_ref: &mut DeclRef<FuncDecl>,
) -> Result<(), V::Err> {
    let mut func = func_ref.borrow_mut();
    visitor.visit_ident(&mut func.name)?;
    for input in &mut func.inputs.node {
        walk_param(visitor, input)?;
    }
    visitor.visit_ty(&mut func.output)?;
    drop(func);
    let func = func_ref.borrow();
    let mut body = func.body.borrow_mut();
    if let Some(ref mut body) = &mut *body {
        visitor.visit_expr(body)?;
    }
    Ok(())
}

pub fn walk_ty<V: VisitorMut>(visitor: &mut V, ty: &mut TyKind) -> Result<(), V::Err> {
    match ty {
        TyKind::List(ref mut element_ty) => visitor.visit_ty(element_ty)?,
        TyKind::Unresolved(ref mut ident) => visitor.visit_ident(ident)?,
        _ => (),
    }
    Ok(())
}

pub fn walk_expr<V: VisitorMut>(visitor: &mut V, e: &mut Expr) -> Result<(), V::Err> {
    match e.deref_mut().kind {
        ExprKind::Var(ref mut ident) => visitor.visit_ident(ident)?,
        ExprKind::Call(ref mut ident, ref mut args) => {
            visitor.visit_ident(ident)?;
            visitor.visit_exprs(args)?;
        }
        ExprKind::Ite(ref mut cond, ref mut lhs, ref mut rhs) => {
            visitor.visit_expr(cond)?;
            visitor.visit_expr(lhs)?;
            visitor.visit_expr(rhs)?;
        }
        ExprKind::Binary(_op, ref mut lhs, ref mut rhs) => {
            visitor.visit_expr(lhs)?;
            visitor.visit_expr(rhs)?;
        }
        ExprKind::Unary(_op, ref mut expr) => visitor.visit_expr(expr)?,
        ExprKind::Cast(ref mut expr) => {
            visitor.visit_expr(expr)?;
        }
        ExprKind::Quant(_op, ref mut quant_vars, ref mut ann, ref mut expr) => {
            for quant_var in quant_vars {
                match quant_var {
                    QuantVar::Shadow(var) => visitor.visit_ident(var)?,
                    QuantVar::Fresh(decl_ref) => {
                        visitor.visit_var_decl(decl_ref)?;
                    }
                }
            }
            walk_quant_ann(visitor, ann)?;
            visitor.visit_expr(expr)?;
        }
        ExprKind::Subst(ref mut ident, ref mut by, ref mut expr) => {
            visitor.visit_ident(ident)?;
            visitor.visit_expr(by)?;
            visitor.visit_expr(expr)?;
        }
        ExprKind::Lit(_) => {}
    }
    Ok(())
}

pub fn walk_quant_ann<V: VisitorMut>(visitor: &mut V, ann: &mut QuantAnn) -> Result<(), V::Err> {
    for trigger in &mut ann.triggers {
        for term in trigger.terms_mut() {
            visitor.visit_expr(term)?;
        }
    }
    Ok(())
}

pub fn walk_stmt<V: VisitorMut>(visitor: &mut V, s: &mut Stmt) -> Result<(), V::Err> {
    match &mut s.node {
        StmtKind::Seq(ref mut block) => {
            visitor.visit_stmts(block)?;
        }
        StmtKind::Var(decl, init) => {
            // Visit the initializer before the declaration can shadow an outer binding.
            if let Some(init) = init {
                visitor.visit_expr(init)?;
            }
            visitor.visit_var_decl(decl)?;
        }
        StmtKind::Assign(ref mut lhses, ref mut rhs) => {
            for lhs in lhses {
                visitor.visit_ident(lhs)?;
            }
            visitor.visit_expr(rhs)?;
        }
        StmtKind::Havoc(_dir, ref mut idents) => {
            for ident in idents {
                visitor.visit_ident(ident)?;
            }
        }
        StmtKind::Assert(_dir, ref mut expr) => {
            visitor.visit_expr(expr)?;
        }
        StmtKind::Assume(_dir, ref mut expr) => {
            visitor.visit_expr(expr)?;
        }
        StmtKind::Compare(_dir, ref mut expr) => {
            visitor.visit_expr(expr)?;
        }
        StmtKind::Negate(_dir) => {}
        StmtKind::Validate(_dir) => {}
        StmtKind::Tick(ref mut expr) => {
            visitor.visit_expr(expr)?;
        }
        StmtKind::Weigh(ref mut expr) => {
            visitor.visit_expr(expr)?;
        }
        StmtKind::Demonic(ref mut block1, ref mut block2) => {
            visitor.visit_block(block1)?;
            visitor.visit_block(block2)?;
        }
        StmtKind::Angelic(ref mut block1, ref mut block2) => {
            visitor.visit_block(block1)?;
            visitor.visit_block(block2)?;
        }
        StmtKind::Additive(ref mut block1, ref mut block2) => {
            visitor.visit_block(block1)?;
            visitor.visit_block(block2)?;
        }
        StmtKind::If(ref mut cond, ref mut block1, ref mut block2) => {
            visitor.visit_expr(cond)?;
            visitor.visit_block(block1)?;
            visitor.visit_block(block2)?;
        }
        StmtKind::While(ref mut cond, ref mut block) => {
            visitor.visit_expr(cond)?;
            visitor.visit_block(block)?;
        }
        StmtKind::Annotation(_, ref mut ident, ref mut args, ref mut stmt) => {
            visitor.visit_ident(ident)?;
            visitor.visit_exprs(args)?;
            visitor.visit_stmt(stmt)?;
        }
        StmtKind::Label(ref mut ident) => {
            visitor.visit_ident(ident)?;
        }
    }
    Ok(())
}

/// A read-only visitor over expressions.
///
/// Unlike [`VisitorMut`], this never takes a mutable reference to an
/// [`Expr`]. Mutable access to a [`super::Shared`] expression clones the node
/// if it is shared, so walking a heavily shared expression (such as a
/// verification condition after unfolding) with a [`VisitorMut`] copies the
/// whole expression into a tree, even if the visitor never writes.
///
/// Only expressions are covered: statements and declarations are not shared,
/// so read-only visitors on them can keep using [`VisitorMut`].
///
/// Note that this still visits a shared sub-expression once per occurrence.
pub trait Visitor: Sized {
    type Err;

    fn visit_expr(&mut self, e: &Expr) -> Result<(), Self::Err> {
        walk_expr_ref(self, e)
    }

    fn visit_exprs(&mut self, es: &[Expr]) -> Result<(), Self::Err> {
        for e in es {
            self.visit_expr(e)?;
        }
        Ok(())
    }

    fn visit_var_decl(&mut self, var_ref: &DeclRef<VarDecl>) -> Result<(), Self::Err> {
        let var_decl = var_ref.borrow();
        self.visit_ident(&var_decl.name)?;
        self.visit_ty(&var_decl.ty)
    }

    fn visit_ty(&mut self, ty: &TyKind) -> Result<(), Self::Err> {
        walk_ty_ref(self, ty)
    }

    fn visit_ident(&mut self, _ident: &Ident) -> Result<(), Self::Err> {
        Ok(())
    }
}

pub fn walk_ty_ref<V: Visitor>(visitor: &mut V, ty: &TyKind) -> Result<(), V::Err> {
    match ty {
        TyKind::List(element_ty) => visitor.visit_ty(element_ty),
        TyKind::Unresolved(ident) => visitor.visit_ident(ident),
        _ => Ok(()),
    }
}

pub fn walk_expr_ref<V: Visitor>(visitor: &mut V, e: &Expr) -> Result<(), V::Err> {
    match &e.kind {
        ExprKind::Var(ident) => visitor.visit_ident(ident),
        ExprKind::Call(ident, args) => {
            visitor.visit_ident(ident)?;
            visitor.visit_exprs(args)
        }
        ExprKind::Ite(cond, lhs, rhs) => {
            visitor.visit_expr(cond)?;
            visitor.visit_expr(lhs)?;
            visitor.visit_expr(rhs)
        }
        ExprKind::Binary(_op, lhs, rhs) => {
            visitor.visit_expr(lhs)?;
            visitor.visit_expr(rhs)
        }
        ExprKind::Unary(_, expr) | ExprKind::Cast(expr) => visitor.visit_expr(expr),
        ExprKind::Quant(_op, quant_vars, ann, expr) => {
            for quant_var in quant_vars {
                match quant_var {
                    QuantVar::Shadow(var) => visitor.visit_ident(var)?,
                    QuantVar::Fresh(decl_ref) => visitor.visit_var_decl(decl_ref)?,
                }
            }
            walk_quant_ann_ref(visitor, ann)?;
            visitor.visit_expr(expr)
        }
        ExprKind::Subst(ident, by, expr) => {
            visitor.visit_ident(ident)?;
            visitor.visit_expr(by)?;
            visitor.visit_expr(expr)
        }
        ExprKind::Lit(_) => Ok(()),
    }
}

pub fn walk_quant_ann_ref<V: Visitor>(visitor: &mut V, ann: &QuantAnn) -> Result<(), V::Err> {
    for trigger in &ann.triggers {
        visitor.visit_exprs(trigger.terms())?;
    }
    Ok(())
}

/// Caches the results of a [`VisitorMut`] pass on shared expressions.
///
/// A [`VisitorMut`] copies every shared node it visits, once per occurrence,
/// so a heavily shared expression turns into a tree. If the result of
/// rewriting an expression only depends on the expression itself, a pass can
/// instead rewrite each shared expression once and reuse the result for its
/// other occurrences. The result is then shared in the same way as the input.
///
/// Keys are kept alive by the cache, so pointers cannot be reused.
#[derive(Default)]
pub struct SharedRewriteCache {
    cache: HashMap<RefEqShared<ExprData>, Expr>,
}

impl SharedRewriteCache {
    /// Start rewriting `e`. If the same shared expression was rewritten
    /// before, replace `e` by the result and return `None`. Otherwise, return
    /// a [`PendingRewrite`] to be passed to [`Self::finish`] with the result.
    pub fn start(&self, e: &mut Expr) -> Option<PendingRewrite> {
        // An expression that is not shared is only visited once.
        if Shared::ref_count(e) == 1 {
            return Some(PendingRewrite(None));
        }
        if let Some(res) = self.cache.get(RefEqShared::ref_cast(e)) {
            *e = res.clone();
            return None;
        }
        Some(PendingRewrite(Some(RefEqShared::new(e.clone()))))
    }

    /// Record `result` as the rewrite of the expression `pending` was
    /// started with.
    pub fn finish(&mut self, pending: PendingRewrite, result: &Expr) {
        if let Some(key) = pending.0 {
            self.cache.insert(key, result.clone());
        }
    }
}

/// A rewrite started with [`SharedRewriteCache::start`].
#[must_use]
pub struct PendingRewrite(Option<RefEqShared<ExprData>>);

/// Test helpers for passes on shared expressions.
#[cfg(test)]
pub mod shared_test {
    use std::collections::HashSet;

    use crate::ast::{
        BinOpKind, Expr, ExprBuilder, ExprData, Ident, Shared, Span, Symbol, TyKind, UnOpKind,
    };

    use super::{walk_expr, walk_expr_ref, Visitor, VisitorMut};

    /// Copies every shared node, so that the result is a tree.
    pub fn unshare(expr: &Expr) -> Expr {
        // A `VisitorMut` that does nothing un-shares every node it visits.
        struct Unshare;
        impl VisitorMut for Unshare {
            type Err = ();
            fn visit_expr(&mut self, e: &mut Expr) -> Result<(), ()> {
                walk_expr(self, e)
            }
        }
        let mut res = Shared::new((**expr).clone());
        Unshare.visit_expr(&mut res).unwrap();
        res
    }

    /// Whether `pred` holds for some node of `expr`, visiting each distinct
    /// node once.
    pub fn any_distinct_node(expr: &Expr, pred: impl Fn(&Expr) -> bool) -> bool {
        struct Finder<F>(HashSet<*const ExprData>, F);
        impl<F: Fn(&Expr) -> bool> Visitor for Finder<F> {
            type Err = ();
            fn visit_expr(&mut self, e: &Expr) -> Result<(), ()> {
                if (self.1)(e) {
                    return Err(());
                }
                if self.0.insert(&**e as *const ExprData) {
                    walk_expr_ref(self, e)?;
                }
                Ok(())
            }
        }
        Finder(HashSet::new(), pred).visit_expr(expr).is_err()
    }

    /// The number of distinct nodes in `expr`, i.e. its size with sharing.
    pub fn num_distinct_nodes(expr: &Expr) -> usize {
        #[derive(Default)]
        struct Counter(HashSet<*const ExprData>);
        impl Visitor for Counter {
            type Err = ();
            fn visit_expr(&mut self, e: &Expr) -> Result<(), ()> {
                if self.0.insert(&**e as *const ExprData) {
                    walk_expr_ref(self, e)?;
                }
                Ok(())
            }
        }
        let mut counter = Counter::default();
        counter.visit_expr(expr).unwrap();
        counter.0.len()
    }

    /// `UInt` variables `x` and `y`, and `n` steps of `(a, b) := (a + b, a + b + 1)`
    /// starting from `(x, y)`. The result has `O(n)` distinct nodes, but
    /// expands to `O(2^n)` nodes.
    pub fn shared_chain(n: usize) -> (Ident, Ident, Expr) {
        let builder = ExprBuilder::new(Span::dummy_span());
        let [x, y] = ["x", "y"].map(|name| Ident::with_dummy_span(Symbol::intern(name)));
        let add = |lhs, rhs| builder.binary(BinOpKind::Add, Some(TyKind::UInt), lhs, rhs);
        let (mut a, mut b) = (
            builder.var_ty(x, TyKind::UInt),
            builder.var_ty(y, TyKind::UInt),
        );
        for _ in 0..n {
            let sum = add(a, b);
            (a, b) = (sum.clone(), add(sum, builder.uint(1)));
        }
        (x, y, add(a, b))
    }

    /// An expression with a shared sub-expression in `\top = e`, `\bot = e`,
    /// `e <= e'`, and plain contexts.
    pub fn shared_lattice_contexts(n: usize) -> Expr {
        let builder = ExprBuilder::new(Span::dummy_span());
        let eureal = Some(TyKind::EUReal);
        let bool_ty = Some(TyKind::Bool);
        let (_, _, chain) = shared_chain(n);
        let cond = builder.binary(BinOpKind::Ge, bool_ty.clone(), chain, builder.uint(0));
        let embed = builder.unary(UnOpKind::Embed, eureal.clone(), cond.clone());
        let iverson = builder.unary(UnOpKind::Iverson, eureal.clone(), cond);
        let inf = builder.binary(
            BinOpKind::Inf,
            eureal.clone(),
            embed.clone(),
            iverson.clone(),
        );
        let top = builder.top_lit(&TyKind::EUReal);
        let eq_top = |e| builder.binary(BinOpKind::Eq, bool_ty.clone(), top.clone(), e);
        let and = |a, b| builder.binary(BinOpKind::And, bool_ty.clone(), a, b);
        let bot = builder.bot_lit(&TyKind::EUReal);
        let eq_bot = |e| builder.binary(BinOpKind::Eq, bool_ty.clone(), bot.clone(), e);
        let leq = builder.binary(BinOpKind::Le, bool_ty.clone(), embed, inf.clone());
        and(
            and(eq_top(inf.clone()), eq_bot(inf.clone())),
            and(and(leq.clone(), leq), eq_top(inf)),
        )
    }
}
