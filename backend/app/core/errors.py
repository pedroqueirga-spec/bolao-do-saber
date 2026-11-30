class AppError(Exception):
    """Erro de negócio com mensagem em pt-BR exibida ao usuário."""

    def __init__(self, message: str, status: int = 400, code: str = "erro"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


class NotFound(AppError):
    def __init__(self, message: str = "Não encontrado."):
        super().__init__(message, 404, "nao_encontrado")


class Forbidden(AppError):
    def __init__(self, message: str = "Você não tem permissão para isso."):
        super().__init__(message, 403, "proibido")


class TooManyRequests(AppError):
    def __init__(self, message: str = "Muitas tentativas. Aguarde um pouco e tente de novo."):
        super().__init__(message, 429, "muitas_tentativas")
