"""Dependency and supply-chain checks."""

from app.schemas import AgentInput, AgentOutput

from .checks import AGENT_NAME as AGENT_NAME
from .checks import run_checks


def run(agent_input: AgentInput) -> AgentOutput:
    return run_checks(agent_input)
