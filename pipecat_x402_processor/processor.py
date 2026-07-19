"""
X402 Payment Processor — a Pipecat FrameProcessor that enforces x402
pay-per-call payment before allowing LLM frames to pass through.

Usage
-----
    processor = X402PaymentProcessor(
        amount_usd=0.01,
        recipient_address="0xabc...",
        payment_checker=my_check_function,
    )
    pipeline = Pipeline([...other_processors..., processor, llm_processor])
"""

from __future__ import annotations

import logging
from enum import Enum, auto
from typing import Awaitable, Callable, Optional

from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    LLMRunFrame,
    StartFrame,
    TextFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Payment state machine
# ---------------------------------------------------------------------------


class PaymentState(Enum):
    """Tracks the payment lifecycle for a session."""

    UNPAID = auto()
    """Initial state — no payment has been received."""

    PENDING = auto()
    """Payment has been requested and we are awaiting confirmation."""

    PAID = auto()
    """Payment confirmed; downstream LLM frames are now allowed."""

    EXPIRED = auto()
    """Payment validity period has lapsed; re-payment required."""


# ---------------------------------------------------------------------------
# Configuration container
# ---------------------------------------------------------------------------


class PaymentConfig:
    """Configuration for the x402 payment gate.

    Attributes
    ----------
    amount_usd : float
        The amount required per session (in USD).
    recipient_address : str
        The cryptocurrency address (or identifier) that should receive
        the payment.
    token_symbol : str
        The token denomination (default ``"USDC"``).
    chain : str
        The blockchain network on which payment is collected
        (default ``"base"``).
    expiry_seconds : int | None
        How long a paid session remains valid before re-payment is
        required. ``None`` (the default) means the session never expires.
    """

    def __init__(
        self,
        *,
        amount_usd: float = 0.01,
        recipient_address: str = "",
        token_symbol: str = "USDC",
        chain: str = "base",
        expiry_seconds: int | None = None,
    ) -> None:
        self.amount_usd = amount_usd
        self.recipient_address = recipient_address
        self.token_symbol = token_symbol
        self.chain = chain
        self.expiry_seconds = expiry_seconds


# ---------------------------------------------------------------------------
# Payment-checker callback type
# ---------------------------------------------------------------------------

PaymentChecker = Callable[
    [str, PaymentConfig],
    Awaitable[bool],
]
"""Async callback that takes a session id and the config, returning
``True`` when payment has been confirmed for that session."""


# ---------------------------------------------------------------------------
# Processor
# ---------------------------------------------------------------------------


class X402PaymentProcessor(FrameProcessor):
    """Pipecat FrameProcessor that gates LLM frames on x402 payment.

    When an ``LLMRunFrame`` arrives from a session that has not yet paid,
    the processor intercepts it, pushes a ``TextFrame`` with payment
    instructions, and drops the LLM frame.  Once payment is received
    (as determined by the ``payment_checker`` callback), downstream frames
    are allowed to pass normally.

    Parameters
    ----------
    payment_checker : PaymentChecker
        An async callable ``(session_id, config) -> bool`` that must be
        provided by the integrator.  Return ``True`` when the session has
        paid.
    config : PaymentConfig | None
        Payment configuration.  A default ``PaymentConfig()`` is used
        when omitted.
    name : str | None
        Optional processor name (passed to ``FrameProcessor``).
    """

    def __init__(
        self,
        *,
        payment_checker: PaymentChecker,
        config: PaymentConfig | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name)

        if payment_checker is None:
            raise ValueError("payment_checker is required")

        self._config = config or PaymentConfig()
        self._payment_checker = payment_checker

        # Per-session payment state:  session_id -> PaymentState
        self._session_states: dict[str, PaymentState] = {}

        # Track the last frame received per session so we can re-allow
        # it once payment arrives (used only for simple cases).
        self._pending_frames: dict[str, LLMRunFrame] = {}

    # ------------------------------------------------------------------
    # Public helpers
    # ------------------------------------------------------------------

    def set_paid(self, session_id: str) -> None:
        """Manually mark a session as paid (useful for testing)."""
        self._session_states[session_id] = PaymentState.PAID

    def reset_session(self, session_id: str) -> None:
        """Reset a session back to unpaid state."""
        self._session_states.pop(session_id, None)
        self._pending_frames.pop(session_id, None)

    @property
    def config(self) -> PaymentConfig:
        """Read-only access to the payment configuration."""
        return self._config

    # ------------------------------------------------------------------
    # Frame processing
    # ------------------------------------------------------------------

    async def process_frame(
        self,
        frame: Frame,
        direction: FrameDirection,
    ) -> None:
        """Process an incoming frame, enforcing payment for LLM frames.

        The pattern follows Pipecat conventions:
            1. Call ``super().process_frame()`` to let the base class
               handle lifecycle frames.
            2. Intercept ``LLMRunFrame`` to check payment.
            3. Push modified / new frames with ``self.push_frame()``.
        """
        # Let the base class handle lifecycle (StartFrame, CancelFrame…)
        await super().process_frame(frame, direction)

        # We only gate downstream (user → LLM) LLMRunFrames.
        if not isinstance(frame, LLMRunFrame):
            await self.push_frame(frame, direction)
            return

        if direction != FrameDirection.DOWNSTREAM:
            await self.push_frame(frame, direction)
            return

        session_id = self._resolve_session_id(frame)

        # ── Check / refresh payment state ──────────────────────────
        state = self._session_states.get(session_id, PaymentState.UNPAID)

        if state == PaymentState.UNPAID:
            # Ask the checker whether this session has already paid
            # (e.g. an off-chain verification).
            try:
                paid = await self._payment_checker(session_id, self._config)
            except Exception as exc:
                logger.exception("Payment checker raised unexpectedly")
                await self.push_error(
                    "Payment verification failed", exception=exc
                )
                return

            if paid:
                self._session_states[session_id] = PaymentState.PAID
            else:
                self._session_states[session_id] = PaymentState.PENDING

            state = self._session_states[session_id]

        # ── Paid → forward the frame ───────────────────────────────
        if state == PaymentState.PAID:
            await self.push_frame(frame, direction)
            return

        # ── Unpaid / Pending → block and instruct ───────────────────
        await self._block_with_payment_instruction(frame, session_id)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _block_with_payment_instruction(
        self,
        frame: LLMRunFrame,
        session_id: str,
    ) -> None:
        """Push a ``TextFrame`` explaining how to pay and drop the LLM frame."""
        cfg = self._config
        instruction = (
            f"Payment required to continue.\n\n"
            f"Please send **{cfg.amount_usd} {cfg.token_symbol}** "
            f"on **{cfg.chain}** to:\n\n"
            f"```\n{cfg.recipient_address}\n```\n\n"
            f"Your session ID is: `{session_id}`\n\n"
            f"Once the transaction is confirmed, your next message "
            f"will be processed."
        )

        # Keep a reference in case we want to retry later
        self._pending_frames[session_id] = frame

        await self.push_frame(TextFrame(instruction), FrameDirection.DOWNSTREAM)

        # Do NOT push the original LLMRunFrame — it is effectively
        # consumed until payment arrives.

    def _resolve_session_id(self, frame: LLMRunFrame) -> str:
        """Derive a session identifier from the frame or a fallback.

        In production this could inspect frame metadata, user-id
        headers, or the ``StartFrame`` session marker.
        """
        # Use the frame's id as a simple default; real deployments
        # should override this or rely on a pipeline-level session id.
        return f"session-{id(frame)}"

    # ------------------------------------------------------------------
    # Lifecycle hooks
    # ------------------------------------------------------------------

    async def cleanup(self) -> None:
        """Clean up per-session state when the pipeline shuts down."""
        self._session_states.clear()
        self._pending_frames.clear()
        await super().cleanup()
