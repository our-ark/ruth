# Recovering the two products in a cross-store question

The AGORA draft adds a controlled comparison to the [original shopping replays](README.md) in [revision 2ecbd58](https://github.com/our-ark/ruth/tree/2ecbd583ef8700f29485964f061e06749314a63b). The [trace generator](selection.py) enumerates 64 cases using the existing test harness. The [saved output](selection.json) includes each input pair, later product selections, foreground site and actual reply destination. The [checker](check.py) recomputes the paper's counts and can repeat all three shopping replays and the 64 comparisons.

## Run the checks

Use Python 3.12 on macOS or Linux from the Ruth repository root. No packages, tokens, or external services are required. The first command scores saved traces with no network. The second also starts local HTTP servers on ephemeral loopback ports and compares both replay outputs with the supplied JSON.

    python3 -BS examples/shopping/replay/check.py
    python3 -BS examples/shopping/replay/check.py --replay --root .

To run only the new comparison and save the complete output, use

    python3 -BS examples/shopping/replay/selection.py . > observed-selection.json
    diff -u examples/shopping/replay/selection.json observed-selection.json

The code under test is unchanged from c7cb77b. We reproduced the comparison on CPython 3.12.13. The shopping client, responder and Telegram delivery are scripted. Both local stores, their HTTP endpoints and the Ruth shopping service run in each trace. Both simulated stores use temporary databases. No orders are placed during the 64 comparisons.

## What the results measure

Each trace has a prior selection A and an in-store question B. The six binary choices are store order, the two selections at send time, the two later selections just before processing B, and the foreground store. The first message is processed before the second one is sent. Activity updates reach the agent before it reads B.

- The responder records the actual input, then returns a fixed acknowledgment. The trace generator reads each store transcript and verifies which message each reply answers. All 64 replies to B reached the original session.
- The price and routing counterfactuals are computed from those records. Replacing B's product with the later choice in the source store changes 32 signed gaps and reverses the cheaper store in 16 traces. Routing to the foreground store would misdirect 32 acknowledgments. These counts depend on the balanced combinations and fixed catalogs.
- The four rows of Table 1 are projections of the same traces. Grouping identical observations and summing the largest target count per group gives 32, 32, 32 and 64 recoverable ordered pairs. These values describe the information available under each projection. No language model was scored.
- For the disclosure check, shopping.py deliberately supplies a budget in prose with the checkbox off. The transcript tests what the delivery path allows. A leakage frequency would require a separate model experiment.
