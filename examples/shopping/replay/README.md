# One Agent, Anywhere

This directory contains two sets of checks for *One Agent, Anywhere: Personal Agents Accompanying Users Across Applications*. Both use [Ruth at c7cb77b](https://github.com/our-ark/ruth/tree/c7cb77b71f1e41a9cbfd89f29ce4886fb386bbb5). The [original preprint package](https://github.com/our-ark/ruth/tree/one-agent-anywhere-v1/examples/shopping/replay) remains available separately.

- **AGORA draft.** [Run the 64 cross-store traces](AGORA.md), inspect [the generator](selection.py) and [its output](selection.json), or [audit all checks](check.py).
- **Preprint.** [The purchase and disclosure script](shopping.py) runs two purchase paths and a separate disclosure check against [these expected results](shopping.json).

## Run everything

From the repository root on macOS or Linux with Python 3.12, run

```sh
python3 -BS examples/shopping/replay/check.py --replay --root .
```

Omit both options to audit the saved JSON without opening local sockets.

## Run only the original shopping replays

The preprint used Python 3.12.14. From the repository root, run

```sh
python3 -BS examples/shopping/replay/shopping.py . > observed-shopping.json
diff -u examples/shopping/replay/shopping.json observed-shopping.json
```

A successful run exits with status 0 and the diff prints nothing. If you downloaded just these files, use a separate checkout of the implementation. From the directory containing both files, run

```sh
git clone https://github.com/our-ark/ruth.git ruth-snapshot
git -C ruth-snapshot checkout --detach c7cb77b71f1e41a9cbfd89f29ce4886fb386bbb5
python3 -BS shopping.py ruth-snapshot > observed-shopping.json
diff -u shopping.json observed-shopping.json
```

No installation or credentials are required. Each run starts two HTTP servers on loopback with separate temporary databases. A script supplies the shopper's requests and the agent's decisions. Local clients stand in for Telegram and the browsers. All orders are simulated.

## Read the output

- **Telegram only.** The `telegram_only` object records the order, chat receipt and zero browser sessions.
- **Store visits.** The top-level product and routing fields record what reached the responder and the two stores. The later tab change leaves the question bound to Arc 01. The order request is retried after a lost receipt. Both attempts use one key and the store records one order.
- **Disclosure.** In a fresh run the STRIDE event reports no opt-in. The scripted responder includes preferences in both the fields and the text. The `disclosure_check` object records the empty structured output and the exact text stored by STRIDE. The check documents a gap in this revision. It gives no estimate of how often a model would produce such a reply.

The script uses the shopping test harness, SDKs and mock catalogs in the checkout passed as its argument. A change in how a later revision handles disclosures can change the expected output.
