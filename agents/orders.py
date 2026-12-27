
from langchain_openai import ChatOpenAI

from agents.base import BaseAgent
from agents.prompts import ORDERS_PROMPT
from mcp_client import EcommerceMCPClient


class OrdersAgent(BaseAgent):
    """Order and delivery support specialist."""

    def __init__(
        self,
        llm: ChatOpenAI,
        mcp_client: EcommerceMCPClient,
    ) -> None:
        super().__init__(
            name="orders",
            prompt=ORDERS_PROMPT,
            llm=llm,
            mcp_client=mcp_client,
        )
