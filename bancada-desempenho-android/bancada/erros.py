"""Erros com mensagens próprias para o operador."""


class BancadaErro(Exception):
    """Erro geral da bancada."""


class AparelhoDesligado(BancadaErro):
    """Não há aparelho online, ou o aparelho desligou-se durante a medição."""


class AparelhoNaoAutorizado(BancadaErro):
    """O aparelho está ligado mas a depuração USB não foi autorizada."""


class AppNaoInstalada(BancadaErro):
    """A app indicada não está instalada no aparelho."""


class RoteiroInvalido(BancadaErro):
    """O ficheiro de roteiro não cumpre o formato esperado."""


class DadosInvalidos(BancadaErro):
    """Os resultados ou a comparação não são válidos."""


class ErroAdb(BancadaErro):
    """Um comando adb falhou (sem ser por o aparelho estar desligado)."""
