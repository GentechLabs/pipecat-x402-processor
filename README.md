# Pipecat x402 Payment Processor

[![License: BSD-2-Clause](https://img.shields.io/badge/License-BSD--2--Clause-blue.svg)](LICENSE)
![Python Version](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12-blue)
![Pipecat Version](https://img.shields.io/badge/pipecat--ai-%3E%3D1.5.0-green)

A [Pipecat](https://github.com/pipecat-ai/pipecat) community integration that
gates LLM inference on [x402](https://x402.org) cryptocurrency
micropayments.  Insert the processor into any pipeline to require a small
on-chain payment before voice or text messages are forwarded to the LLM.

---

## Features

- **Pay-per-call LLM gating** — blocks `LLMRunFrame` until payment is confirmed.
- **Per-session state tracking** — each conversation session gets its own
  unpaid / pending / paid state machine.
- **Custom checker callback** — supply your own async function that queries
  an on-chain indexer, an x402 HTTP endpoint, or any payment verifier.
- **Configurable** — set the amount (USD), token, chain, and recipient address.
- **Drop-in FrameProcessor** — works with any Pipecat pipeline without
  framework changes.

## Requirements

- Python 3.10+
- `pipecat-ai` >= 1.5.0 (installs `pipecat-ai[cli]` for the CLI runner)

## Installation

### From source (recommended for community integrations)

```bash
cd /root/repos/pipecat-x402-processor
pip install -e .
```

### With uv (fast)

```bash
cd /root/repos/pipecat-x402-processor
uv pip install -e .
```

### Direct pip from a Git URL (once published)

```bash
pip install git+https://github.com/YOUR_ORG/pipecat-x402-processor.git
```

## Quick Start

```python
import asyncio
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineTask
from pipecat.processors.frame_processor import FrameProcessor
from pipecat_x402_processor import X402PaymentProcessor, PaymentConfig


async def my_payment_checker(session_id: str, config: PaymentConfig) -> bool:
    """Return True when the session has paid."""
    # Query your payment backend here…
    return False


async def main():
    gate = X402PaymentProcessor(
        payment_checker=my_payment_checker,
        config=PaymentConfig(
            amount_usd=0.01,
            recipient_address="0xYourAddressHere...",
            token_symbol="USDC",
            chain="base",
        ),
    )

    pipeline = Pipeline([
        # … source processors …
        gate,
        # … LLM processor …
    ])

    task = PipelineTask(pipeline)
    runner = PipelineRunner()
    await runner.run(task)


asyncio.run(main())
```

## How It Works

```
User says "Hello"
       │
       ▼
┌──────────────────────────┐
│  X402PaymentProcessor    │
│                          │
│  ┌─ Session UNPAID? ──┐ │
│  │  → Push TextFrame   │ │
│  │    (payment instr.)  │ │
│  │  → Drop LLMRunFrame  │ │
│  └─────────────────────┘ │
│                          │
│  ┌─ Session PAID? ────┐ │
│  │  → Forward frame    │ │
│  │    to LLM           │ │
│  └─────────────────────┘ │
└──────────────────────────┘
       │
       ▼
    LLM Processor
```

1. A user sends a message (producing an `LLMRunFrame` downstream).
2. `X402PaymentProcessor` checks the session's payment state.
3. If **unpaid**, it pushes a `TextFrame` with payment instructions
   (amount, token, chain, recipient address) and **drops** the LLM frame.
4. Once payment is confirmed by the `payment_checker` callback, the session
   transitions to `PAID` and subsequent frames pass through to the LLM.
5. The payment state is tracked **per-session** and can optionally expire
   after a configurable timeout.

## API Reference

### `X402PaymentProcessor`

| Argument | Type | Default | Description |
|---|---|---|---|
| `payment_checker` | `PaymentChecker` | **required** | Async callback `(session_id, config) -> bool` |
| `config` | `PaymentConfig \| None` | `PaymentConfig()` | Payment configuration |
| `name` | `str \| None` | `None` | Processor name for logging |

**Methods:**

- `set_paid(session_id: str)` — Manually mark a session as paid.
- `reset_session(session_id: str)` — Reset a session to unpaid.

### `PaymentConfig`

| Attribute | Type | Default | Description |
|---|---|---|---|
| `amount_usd` | `float` | `0.01` | Required payment per session (USD) |
| `recipient_address` | `str` | `""` | Crypto address to receive payment |
| `token_symbol` | `str` | `"USDC"` | Token denomination |
| `chain` | `str` | `"base"` | Blockchain network |
| `expiry_seconds` | `int \| None` | `None` | Session validity duration |

### `PaymentState`

Enum with values `UNPAID`, `PENDING`, `PAID`, `EXPIRED`.

## Payment Checker Callback

The `payment_checker` is the integration point for your payment
infrastructure. It receives a session ID and the `PaymentConfig` and must
return `True` when the session's payment has been confirmed.

```python
async def check_onchain(session_id: str, config: PaymentConfig) -> bool:
    \"\"\"Query an on-chain USDC balance for the session.\"\"\"
    # Use web3, ethers.js, or an x402 endpoint
    balance = await get_usdc_balance(config.recipient_address, config.chain)
    return balance >= config.amount_usd
```

## Running the Example

```bash
cd /root/repos/pipecat-x402-processor
pip install -e .
python examples/basic_usage.py
```

The example demonstrates:
1. A first message being **blocked** with payment instructions.
2. A mock payment being simulated.
3. A second message being **allowed** through.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## License

BSD-2-Clause — see [LICENSE](LICENSE).

## Contributing

This is a community integration for the Pipecat ecosystem.  Issues, pull
requests, and improvements are welcome.  If you add support for a real
blockchain backend, consider updating the example to use it.
