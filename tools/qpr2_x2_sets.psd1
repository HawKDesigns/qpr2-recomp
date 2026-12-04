# Phase 0 experiment X2: removal sets of the reference's unproven options.
#
# Every variable below is on in the reference (runtime default or
# tools/qpr2_runtime.psd1) with no measured gain recorded since clean v1
# (QPR2_CLEAN_RESTART_DESIGN.md section 3, class "Unproven-on"), except set F,
# which re-checks two Proven items whose evidence predates the hardware output
# stage. `rebuild-and-run.ps1 -X2Off <set>` forces each variable of the set to
# "0" for that run and records the set in run.json (x2_off, x2_variables).
#
# Procedure (matched pairs, order alternated, Benchmark mode, Dunes race with
# the F5/F6/F7 marks): reference, set off, set off, reference; compare the
# middle two against the outer two with `qpr2_research runs compare`. A set
# with no measurable gain and no visual change is removed in clean v2; a set
# with a gain is split. Run "All" first: if it shows no loss, A-D go in one
# step.
#
# tools/test_qpr2_x2_sets.py checks that every variable here is read by the
# runtime in a form where "0" turns it off, and that no set holds a Core item.
@{
    Sets = @{
        # Readback and surface publication.
        A = @(
            "RECOMP_GPU_ROTATE_SURFACES",       # measured no effect, Nov 13
            "RECOMP_GPU_PARTIAL_READBACK",      # 1-2% bytes, no fps, Nov 13
            "RECOMP_GPU_READBACK_SIMD",
            "RECOMP_GPU_BATCH_READBACK",
            "RECOMP_GPU_RETIRE_RESUMED_PIXELS",
            "RECOMP_GPU_SEED_REUSE"
        )
        # Upload paths and stream coalescing.
        B = @(
            "RECOMP_GPU_UPLOAD_CACHE",
            "RECOMP_GPU_UPLOAD_STREAM",
            "RECOMP_GPU_MIXED_UPLOAD_COALESCE",
            "RECOMP_GPU_STREAM_UNION",
            "RECOMP_GPU_RAW_UPLOAD_STREAM",
            "RECOMP_GPU_RAW_FAST_RESERVE",
            "RECOMP_GPU_BULK_TEXTURE",
            "RECOMP_GPU_BATCH_UPLOADS"
        )
        # Material and emulated-pixel-path refinements (mostly the pre-hardware
        # output stage ROV path).
        C = @(
            "RECOMP_GPU_QUAD_SAMPLING",
            "RECOMP_GPU_VECTOR_COMBINERS",
            "RECOMP_GPU_EMPTY_REJECT",
            "RECOMP_GPU_EMPTY_STATS",
            "RECOMP_GPU_COMPACT_MATERIALS",
            "RECOMP_GPU_LITERAL_MATERIALS",
            "RECOMP_GPU_SKIP_UNCHANGED",
            "RECOMP_GPU_STAGE_LIVENESS",
            "RECOMP_GPU_STATE_INTERN",
            "RECOMP_GPU_NATIVE_SIMPLE",
            "RECOMP_GPU_MICRO_FUSE"
        )
        # Mesh cache policy and point bounds.
        D = @(
            "RECOMP_GPU_MESH_CACHE_2Q",
            "RECOMP_GPU_MESH_CACHE_BALANCE",
            "RECOMP_GPU_MESH_WORD_HASH",
            "RECOMP_GPU_POINT_BOUNDS"
        )
        # Completion batching across slices. Expected to matter; measured
        # separately so it cannot hide a set that does not.
        E = @(
            "RECOMP_GPU_FENCE_BATCH",
            "RECOMP_GPU_EVENT_BATCH",
            "RECOMP_GPU_SLICE_PIPELINE",
            "RECOMP_GPU_REPORT_ONLY",
            "RECOMP_GPU_DISJOINT_CLEAR",
            "RECOMP_GPU_TARGET_POOL"
        )
        # Proven items re-checked (evidence older than the hardware stage).
        F = @(
            "RECOMP_GPU_TEXTURE_WATCH",
            "RECOMP_GPU_ACCESS_CACHE"
        )
    }
    # Shorthand: the four sets with no expected dependency, in one run.
    Groups = @{
        All = @("A", "B", "C", "D")
    }
}
