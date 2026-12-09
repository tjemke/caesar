//! Verification of "core" HeyVL, i.e. HeyVL with desugared proof rule
//! encodings. This code does the lowering of core HeyVL to a (quantitative)
//! proof obligation.

use std::fmt;

use ariadne::ReportKind;
use itertools::Itertools;

use crate::{
    ast::{
        visit::VisitorMut, Block, DeclKind, Diagnostic, Direction, Expr, ExprBuilder, Label, Span,
        TyKind, UnOpKind,
    },
    depgraph::{DepGraph, Dependencies},
    driver::{
        commands::{
            options::{LanguageServerOptions, PassifyConfig, PassifyReport, SliceOptions},
            verify::VerifyCommand,
        },
        error::CaesarError,
        front::SourceUnit,
        item::SourceUnitName,
        quant_proof::QuantVcProveTask,
    },
    opt::passify::{KeptStatements, Passify, PassifyError},
    pretty::{Doc, SimplePretty},
    procs::{
        proc_verify::{encode_proc_verify, to_direction_lower_bounds},
        SpecCall,
    },
    proof_rules::calculus::ProcSoundness,
    resource_limits::LimitsRef,
    servers::Server,
    slicing::{
        selection::SliceSelection,
        transform::{SliceStmts, StmtSliceVisitor},
    },
    tyctx::TyCtx,
    vc::{explain::VcExplanation, vcgen::Vcgen},
};

use tracing::instrument;

/// Lower a core verification task into a quantitative vc prove task: apply
/// desugaring for spec calls, preparing slicing, and verification condition
/// generation.
pub fn lower_core_verify_task(
    tcx: &mut TyCtx,
    name: &SourceUnitName,
    options: &VerifyCommand,
    limits_ref: &LimitsRef,
    server: &mut dyn Server,
    task: &mut CoreVerifyTask,
) -> Result<(QuantVcProveTask, SliceStmts), CaesarError> {
    // 1. Desugaring
    task.desugar_spec_calls(tcx, name.to_string())?;

    if !options.passify_options.no_passify {
        let result = task.passify(tcx, options.passify_options.config());
        report_passify(name, options.passify_options.passify_report, result, server)?;
    }

    // 2. Preparing slicing
    let slice_stmts = task.prepare_slicing(&options.slice_options, tcx, server)?;

    // print HeyVL core after desugaring if requested
    if options.debug_options.print_core {
        println!("{}: HeyVL core query:\n{}\n", name, *task);
    }

    // 3. Verification condition generation
    let vc = task.vcgen(limits_ref, tcx, &options.lsp_options, server)?;

    Ok((vc, slice_stmts))
}

/// Report what passification left out, as `--passify-report` asks.
fn report_passify(
    name: &SourceUnitName,
    report: PassifyReport,
    result: Result<KeptStatements, PassifyError>,
    server: &mut dyn Server,
) -> Result<(), CaesarError> {
    if report == PassifyReport::Silent {
        return Ok(());
    }
    match result {
        Ok(kept) => {
            let Some((_, (_, first_span))) = kept.first() else {
                return Ok(());
            };
            let summary = kept
                .iter()
                .map(|(reason, (count, _))| format!("{count} × {reason}"))
                .join(", ");
            let diagnostic = Diagnostic::new(ReportKind::Warning, *first_span)
                .with_message(format!(
                    "passification of {name} kept statements unpassified: {summary}"
                ))
                .with_label(Label::new(*first_span).with_message("first kept statement"));
            server.add_diagnostic(diagnostic)
        }
        Err(PassifyError::GaveUp { span, reason }) => {
            let kind = if report == PassifyReport::Error {
                ReportKind::Error
            } else {
                ReportKind::Warning
            };
            let diagnostic = Diagnostic::new(kind, span)
                .with_message(format!(
                    "passification gave up on {name}, which is verified unpassified"
                ))
                .with_label(Label::new(span).with_message(reason.to_string()));
            if report == PassifyReport::Error {
                Err(diagnostic.into())
            } else {
                server.add_diagnostic(diagnostic)
            }
        }
    }
}

/// A block of HeyVL statements to be verified with a certain [`Direction`].
#[derive(Debug, Clone)]
pub struct CoreVerifyTask {
    pub deps: Dependencies,
    pub direction: Direction,
    pub block: Block,
    pub proc_soundness: ProcSoundness,
}

impl CoreVerifyTask {
    /// Convert this source unit into a [`CoreVerifyTask`]. Some declarations,
    /// such as domains or functions, do not generate any verify units. In these
    /// cases, `None` is returned.
    pub fn from_source_unit(mut source_unit: SourceUnit, depgraph: &mut DepGraph) -> Option<Self> {
        let deps = match &mut source_unit {
            SourceUnit::Decl(decl) => depgraph.get_reachable([decl.name()]),
            SourceUnit::Raw(block) => {
                assert!(depgraph.current_deps.is_empty());
                depgraph.visit_block(block).unwrap();
                let current_deps = std::mem::take(&mut depgraph.current_deps);
                depgraph.get_reachable(current_deps)
            }
        };

        match source_unit {
            SourceUnit::Decl(decl) => {
                match decl {
                    DeclKind::ProcDecl(proc_decl) => {
                        let (direction, block) = encode_proc_verify(&proc_decl.borrow())?;
                        Some(CoreVerifyTask {
                            deps,
                            direction,
                            block,
                            proc_soundness: ProcSoundness::default(),
                        })
                    }
                    DeclKind::DomainDecl(_domain_decl) => None, // TODO: check that the axioms are not contradictions
                    DeclKind::FuncDecl(_func_decl) => None,
                    _ => unreachable!(), // axioms and variable declarations are not allowed on the top level
                }
            }
            SourceUnit::Raw(block) => Some(CoreVerifyTask {
                deps,
                direction: Direction::Down,
                block,
                proc_soundness: ProcSoundness::default(),
            }),
        }
    }

    /// Desugar assignments with procedure calls.
    #[instrument(skip_all)]
    pub fn desugar_spec_calls(&mut self, tcx: &mut TyCtx, name: String) -> Result<(), CaesarError> {
        // Pass the context direction to the SpecCall so that it can check direction compatibility with called procedures
        let mut spec_call = SpecCall::new(tcx, self.direction, name);
        let res = spec_call.visit_block(&mut self.block);

        Ok(res.map_err(|ann_err| ann_err.diagnostic())?)
    }

    /// Passify a copy of the block and use it, unless passification gives up
    /// on the task; then the block stays as it is. Returns the statements that
    /// were kept unpassified.
    #[instrument(skip_all)]
    pub fn passify(
        &mut self,
        tcx: &mut TyCtx,
        config: PassifyConfig,
    ) -> Result<KeptStatements, PassifyError> {
        // Passify gets the direction so that we can apply the transformation according to the proc direction
        let mut pass = Passify::new(tcx, self.direction, config);
        let mut passified_block = self.block.clone();
        pass.visit_block(&mut passified_block)?;
        self.block = passified_block;
        Ok(pass.kept())
    }

    /// Prepare the code for slicing.
    #[instrument(skip_all)]
    pub fn prepare_slicing(
        &mut self,
        options: &SliceOptions,
        tcx: &mut TyCtx,
        server: &mut dyn Server,
    ) -> Result<SliceStmts, CaesarError> {
        let mut selection = SliceSelection::default();
        if !options.no_slice_error {
            selection |= SliceSelection::FAILURE_SELECTION;
        }
        selection.slice_ticks = options.slice_ticks;
        selection.slice_sampling = options.slice_sampling;
        if options.slice_verify {
            selection |= SliceSelection::VERIFIED_SELECTION;
        }
        let mut stmt_slicer = StmtSliceVisitor::new(tcx, self.direction, selection);
        let res = stmt_slicer.visit_block(&mut self.block);
        if let Err(err) = res {
            server.add_or_throw_diagnostic(err.to_diagnostic())?;
        }
        Ok(stmt_slicer.finish())
    }

    /// Generate the verification conditions with post-expectation `∞` or `0`
    /// depending on the direction (down or up, respectively).
    ///
    /// The desugaring must have already taken place.
    ///
    /// If core explanations are enabled, they will be computed and added to the server.
    #[instrument(skip_all)]
    pub fn vcgen(
        &self,
        limits_ref: &LimitsRef,
        tcx: &TyCtx,
        lsp_options: &LanguageServerOptions,
        server: &mut dyn Server,
    ) -> Result<QuantVcProveTask, CaesarError> {
        let explanations = lsp_options
            .explain_core_vc
            .then(|| VcExplanation::new(self.direction));

        let mut vcgen = Vcgen::new(tcx, limits_ref, explanations);

        let terminal = top_lit_in_lattice(self.direction, &TyKind::EUReal);
        let expr = vcgen.vcgen_block(&self.block, terminal)?;

        if let Some(explanation) = vcgen.explanation {
            server.add_vc_explanation(explanation)?;
        }

        Ok(QuantVcProveTask {
            deps: self.deps.clone(),
            direction: self.direction,
            expr,
        })
    }
}

fn top_lit_in_lattice(dir: Direction, ty: &TyKind) -> Expr {
    let builder = ExprBuilder::new(Span::dummy_span());
    match dir {
        Direction::Down => builder.top_lit(ty),
        Direction::Up => {
            // this should just be builder.bot_lit(ty), but unfortunately this
            // introduces some regressions and Z3 suddenly won't terminate on
            // some examples.
            //
            // TODO: change this back and debug why it couldn't be just bot.
            builder.unary(UnOpKind::Non, Some(TyKind::EUReal), builder.top_lit(ty))
        }
    }
}

impl SimplePretty for CoreVerifyTask {
    fn pretty(&self) -> Doc {
        let lower_bounds = to_direction_lower_bounds(self.clone());
        assert_eq!(lower_bounds.direction, Direction::Down);
        lower_bounds.block.pretty()
    }
}

impl fmt::Display for CoreVerifyTask {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.pretty().render_fmt(140, f)
    }
}
