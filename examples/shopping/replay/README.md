# One Agent, Anywhere

This replay accompanies *One Agent, Anywhere: Personal Agents Accompanying Users Across Applications*. It runs the two purchase paths and the separate disclosure check in Section 3. The code under test is [Ruth at c7cb77b](https://github.com/our-ark/ruth/tree/c7cb77b71f1e41a9cbfd89f29ce4886fb386bbb5). This snapshot adds only the replay, its expected output and these instructions.

## Run from this snapshot

Use Python 3.12 on macOS or Linux. We ran the checks with Python 3.12.14. From the root of this repository at the artifact revision, run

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
