from prismo.coleta import reaproveitamento, snapshot
from prismo.coleta.__main__ import main
from prismo.coleta.comum import Contexto, ErroColeta


def test_um_item_que_falha_nao_impede_os_outros(tmp_path, monkeypatch):
    def falha(*a):
        raise ErroColeta("sem arquivo")

    monkeypatch.setattr(reaproveitamento, "ITENS", {"a": falha, "b": lambda ctx, cnpjs, ate: f"{cnpjs[0]} {ate}"})
    feitos, erros = reaproveitamento.executar(Contexto(tmp_path, offline=True), "62232889", 202609)
    assert feitos == {"b": "62232889 202609"} and erros == ["a: sem arquivo"]


def test_padroes_cobrem_as_tres_origens():
    assert set(snapshot.PADROES_REAPROVEITAMENTO) == {"KMV", "DadosMercadoEstr", "RiscosClimaticos"}


def test_cli_offline_sem_cache_relata_as_falhas(tmp_path, capsys):
    assert main(["reaproveitamento", "--config", "config/exemplo.yaml", "--dir", str(tmp_path), "--offline",
                 "--ate", "202609"]) == 1
    assert capsys.readouterr().out.count("FALHA:") == 6
