"""
Pipecat x402 Payment Processor — community integration for pay-per-call LLM pipelines.

x402 is an HTTP 402 Payment Required standard that enables AI agents to
accept cryptocurrency micropayments before processing requests. This
processor integrates x402 payment verification directly into a Pipecat
voice/video pipeline, blocking LLM inference until payment is confirmed.
"""

from .processor import X402PaymentProcessor, PaymentState, PaymentConfig

__all__ = [
    "X402PaymentProcessor",
    "PaymentState",
    "PaymentConfig",
]

__version__ = "0.1.0"
