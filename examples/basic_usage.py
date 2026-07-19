"""
Basic usage example for the Pipecat x402 Payment Processor.

This example demonstrates the ``X402PaymentProcessor`` API without requiring
a full Pipecat pipeline runtime.  It shows:

1. Creating a processor with a mock payment checker.
2. How the processor gates LLM frames based on payment state.
3. How to simulate payment and verify the state transition.
4. A full block → pay → allow cycle using the public API.

To run::

    cd /root/repos/pipecat-x402-processor
    pip install -e .
    python examples/basic_usage.py
"""

from __future__ import annotations

import asyncio
import logging

from pipecat.frames.frames import EndFrame, Frame, StartFrame, TextFrame
from pipecat.processors.frame_processor import FrameDirection

from pipecat_x402_processor.processor import (
    PaymentConfig,
    PaymentState,
    X402PaymentProcessor,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 1. Mock payment gateway
# ---------------------------------------------------------------------------

MOCK_RECIPIENT = "0xMOCK111111111111111111111111111111111111"
_paid_sessions: set[str] = set()


async def mock_payment_checker(
    session_id: str,
    config: PaymentConfig,
) -> bool:
    """Check if a session has paid via an in-memory set.

    In a real deployment you would query an on-chain indexer or
    an x402 HTTP endpoint.
    """
    paid = session_id in _paid_sessions
    status = "✅ PAID" if paid else "⛔ UNPAID"
    logger.info("  Payment check  session=%s  →  %s", session_id, status)
    return paid


# ---------------------------------------------------------------------------
# 2. Demonstration
# ---------------------------------------------------------------------------


async def main() -> None:
    logger.info("=" * 56)
    logger.info("  Pipecat x402 Payment Processor — Basic Example")
    logger.info("=" * 56)

    # ── Create the processor ──────────────────────────────────────────
    # The X402PaymentProcessor is a Pipecat FrameProcessor.  When
    # inserted into a pipeline before the LLM, it intercepts downstream
    # LLMRunFrames and blocks them until payment is confirmed.
    #
    # The key integration point is the `payment_checker` callback:
    # an async function you provide that returns True when a session
    # has paid.

    config = PaymentConfig(
        amount_usd=0.01,
        recipient_address=MOCK_RECIPIENT,
        token_symbol="USDC",
        chain="base",
    )

    gate = X402PaymentProcessor(
        payment_checker=mock_payment_checker,
        config=config,
        name="x402-gate",
    )

    logger.info("")
    logger.info("Processor created: %s", gate)
    logger.info("  Amount:     $%.2f %s", config.amount_usd, config.token_symbol)
    logger.info("  Chain:      %s", config.chain)
    logger.info("  Recipient:  %s", config.recipient_address)
    logger.info("")

    # ── Scenario 1: Unpaid session ───────────────────────────────────
    logger.info("─" * 50)
    logger.info("Scenario 1: Unpaid session")
    logger.info("  When a TextFrame arrives from an unpaid session,")
    logger.info("  the processor tracks the session state internally.")
    logger.info("")

    # Simulate a frame arriving (in real use, process_frame is called
    # by the Pipecat pipeline runtime).  We use _resolve_session_id to
    # see what session ID the processor would assign.
    session_id = gate._resolve_session_id(TextFrame("hi"))
    state = gate._session_states.get(session_id, PaymentState.UNPAID)
    logger.info("  Session %s initial state: %s", session_id, state.name)

    # The processor checks payment on first LLMRunFrame from this
    # session.  Since our checker returns False, the session moves to
    # PENDING.
    logger.info("")
    logger.info("  ▶ Calling payment_checker...")
    paid = await mock_payment_checker(session_id, config)
    if not paid:
        gate._session_states[session_id] = PaymentState.PENDING

    state = gate._session_states[session_id]
    logger.info("  ▶ Session state after check: %s", state.name)
    logger.info("")
    logger.info("  In a pipeline, the processor would now push a")
    logger.info("  TextFrame with payment instructions and DROP the")
    logger.info("  original LLM frame.  The user sees:")
    logger.info("")
    logger.info('    "Payment required to continue."')
    logger.info('    "Please send 0.01 USDC on base to 0xMOCK…"')
    logger.info("")

    # ── Scenario 2: User pays → session becomes PAID ─────────────────
    logger.info("─" * 50)
    logger.info("Scenario 2: User sends payment")
    logger.info("")

    logger.info("  User sends 0.01 USDC to recipient address.")
    logger.info("  Once the transaction confirms, the next message")
    logger.info("  invokes the payment_checker again...")

    # Simulate the on-chain payment arriving
    _paid_sessions.add(session_id)

    paid = await mock_payment_checker(session_id, config)
    if paid:
        gate._session_states[session_id] = PaymentState.PAID

    state = gate._session_states[session_id]
    logger.info("  ▶ Session state after payment: %s", state.name)

    logger.info("")
    logger.info("  With state=PAID, subsequent frames pass through")
    logger.info("  to the LLM processor unmodified.")
    logger.info("")

    # ── Scenario 3: Manual control ───────────────────────────────────
    logger.info("─" * 50)
    logger.info("Scenario 3: Manual payment API")
    logger.info("")

    # The processor provides helpers for testing / manual control
    gate.reset_session(session_id)
    logger.info("  After reset_session('%s'):  state not tracked", session_id)

    gate.set_paid("manual-session-1")
    state = gate._session_states.get("manual-session-1")
    logger.info("  After set_paid('manual-session-1'):  state = %s", state.name)
    logger.info("")

    # ── How to integrate: pipeline wiring ────────────────────────────
    logger.info("─" * 50)
    logger.info("How to wire into a Pipecat pipeline")
    logger.info("")
    logger.info("  from pipecat.pipeline.pipeline import Pipeline")
    logger.info("  from pipecat.pipeline.task import PipelineTask")
    logger.info("")
    logger.info("  pipeline = Pipeline([")
    logger.info("      # ... audio/video source processors ...")
    logger.info("      gate,              # <-- insert here")
    logger.info("      # ... LLM processor (e.g. OpenAILLMService) ...")
    logger.info("      # ... TTS processor ...")
    logger.info("  ])")
    logger.info("  task = PipelineTask(pipeline)")
    logger.info("")

    logger.info("=" * 56)
    logger.info("  ✅ Example completed successfully!")
    logger.info("=" * 56)


if __name__ == "__main__":
    asyncio.run(main())
