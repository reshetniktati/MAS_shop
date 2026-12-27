
from langchain_openai import ChatOpenAI

from agents.base import BaseAgent
from agents.prompts import BILLING_PROMPT
from mcp_client import EcommerceMCPClient


class BillingAgent(BaseAgent):
    """Payment and refund support specialist."""

    def __init__(
        self,
        llm: ChatOpenAI,
        mcp_client: EcommerceMCPClient,
    ) -> None:
        super().__init__(
            name="billing",
            prompt=BILLING_PROMPT,
            llm=llm,
            mcp_client=mcp_client,
        )
