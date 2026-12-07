"""The four modes of a run: planner, drafter, measure and finalize.

Built: ``interview`` (the brief interview, a screenless state machine), ``planner`` (complete
the brief, write down the metric, build and check the outline) and ``measure`` (Stage 1 of the
editing loop: ``ModelUtilityScorer``, ``ModelDisjointednessScorer`` and ``ModelMeasurer``);
their prompts are files in ``prompts/``. Planned: ``drafter`` (write the initial draft) and
``finalize`` (stitch and humanize)."""
