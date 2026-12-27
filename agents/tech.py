
from langchain_openai import ChatOpenAI

from agents.base import BaseAgent
from agents.prompts import TECH_PROMPT
from mcp_client import EcommerceMCPClient


class TechAgent(BaseAgent):
    """Technical customer support specialist."""

    def __init__(
        self,
        llm: ChatOpenAI,
        mcp_client: EcommerceMCPClient,
    ) -> None:
        super().__init__(
            name="tech",
            prompt=TECH_PROMPT,
            llm=llm,
            mcp_client=mcp_client,
        )
