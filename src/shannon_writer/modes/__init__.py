"""The four modes of a run: planner, drafter, measure and finalize.

Built: ``interview`` (the brief interview, a screenless state machine), ``planner`` (complete
the brief, write down the metric, build and check the outline), ``drafter`` (write the initial
draft, and new paragraphs for key points that went missing), ``measure`` (Stage 1 of the
editing loop: ``ModelUtilityScorer``, ``ModelDisjointednessScorer`` and ``ModelMeasurer``) and
``finalize`` (stitch, humanize and the final check). Their prompts are files in ``prompts/``."""
