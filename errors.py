
class GuardrailError(Exception):
    """Базова помилка системи безпеки."""


class PromptInjectionError(GuardrailError):
    """Виявлено потенційний prompt injection."""


class InputValidationError(GuardrailError):
    """Некоректний вхідний запит."""


class ToolAccessDeniedError(GuardrailError):
    """Агент не має доступу до інструмента."""


class ToolArgumentValidationError(GuardrailError):
    """Некоректні аргументи інструмента."""


class ApprovalRequiredError(GuardrailError):
    """Операція потребує підтвердження оператора."""
