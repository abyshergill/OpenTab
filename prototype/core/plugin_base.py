from abc import ABC, abstractmethod

class StatFunctionPlugin(ABC):
    """Base OOP interface for all statistical procedures in OpenTab."""
    
    def __init__(self, name: str, category: str):
        self.name = name
        self.category = category

    @abstractmethod
    def execute(self, dataset: dict) -> str:
        """Executes the analysis algorithm and returns formatted output."""
        pass