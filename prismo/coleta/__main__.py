"""CLI: python -m prismo.coleta {bcb,perfil,mercado,cvm,inventario,reaproveitamento,status}"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date
from pathlib import Path

from prismo.coleta import (anbima, correcoes, cotahist_hist, cvm, dre, eventos, fator_banco, focus, ifdata, inventario, kmv, ligacao, macro_ext,
                           perfil_ifdata, reaproveitamento, retornos, scrdata, sgs, snapshot)
from prismo.coleta.comum import DIR_PUBLICOS, Contexto, ErroColeta
from prismo.config import carregar_config


def _contexto(a) -> Contexto:
    return Contexto(dir=Path(a.dir), offline=a.offline, forcar=getattr(a, "forcar", False))


def _bcb(a) -> int:
    cfg = carregar_config(a.config)
    ctx = _contexto(a)
    falhas: list[str] = []

    def ifd():
        ultimo = ifdata.ultimo_disponivel(ctx, ifdata.anomes_de(date.today()))
        base = ifdata.ultimo_disponivel(ctx, ifdata.anomes_de(cfg.data_base))
        print(f"IF.data: data-base da rodada {base}; última publicada {ultimo}")
        ok = ifdata.coletar_historico(ctx, ultimo)
        print(f"IF.data: {len(ok)} trimestres em cache ({ok[0]} a {ok[-1]})")
        return []

    for nome, fonte in (("IF.data", ifd), ("SCR.data", lambda: scrdata.coletar(ctx)),
                        ("SGS", lambda: sgs.coletar(ctx)), ("Focus", lambda: focus.coletar(ctx))):
        try:
            falhas += fonte()
            print(f"{nome}: concluído")
        except ErroColeta as exc:
            falhas.append(f"{nome}: {exc}")
    for f in falhas:
        print(f"FALHA: {f}")
    return 1 if falhas else 0


def _perfil(a) -> int:
    cfg = carregar_config(a.config)
    try:
        r = perfil_ifdata.construir(a.cnpj or cfg.cnpj_banco, cfg.data_base, _contexto(a))
    except ErroColeta as exc:
        print(f"ERRO: {exc}")
        return 1
    if not a.cnpj and r.perfil.segmento != cfg.segmento:
        print(f"AVISO: segmento do config ({cfg.segmento}) difere do cadastro ({r.perfil.segmento}); "
              "usando o do cadastro")
    if not a.cnpj and r.banco.nome.casefold() != cfg.nome_banco.casefold():
        print(f"AVISO: o CNPJ {cfg.cnpj_banco} é de '{r.banco.nome}', e o config diz '{cfg.nome_banco}'")
    if not a.cnpj and cfg.estagios is not None:
        r.perfil = r.perfil.com_estagios_do_config(cfg)
        r.perfil.salvar(r.arquivo)
    fator_banco.anexar_ao_perfil(_contexto(a), r.arquivo)
    imprimir(r)
    return 0


def imprimir(r: perfil_ifdata.Resultado) -> None:
    pior = r.maior_desvio
    print(f"{r.perfil.nome} | {r.perfil.segmento} | data-base {r.data_base} | saldo total R$ {r.perfil.saldo_total:,.3f}")
    print(f"  aberturas imputadas: {r.n_imputadas} | maior desvio de conciliação: {pior.diferenca_pct:.3f}% "
          f"({pior.abertura})")
    print(f"  exterior excluído: R$ {r.perfil.saldo_exterior_excluido:,.3f} ({r.perfil.pct_exterior_excluido:.3f}%) | "
          f"rating {r.perfil.data_base_rating} (defasado: {'sim' if r.perfil.rating_defasado else 'não'}) | "
          f"provisão {r.perfil.provisao_total / r.perfil.saldo_total:.3%}")
    print(f"  provisão R$ {r.perfil.provisao_total:,.3f}")
    if r.perfil.estagio:
        print("  estágios (" + r.perfil.estagio_origem + "): "
              + ", ".join(f"{k}={100 * v:.3f}%" for k, v in r.perfil.estagio.items())
              + "".join(f" | estágio {k}: {v}" for k, v in r.perfil.estagio_marcas.items()))
    for x in r.conciliacao.itertuples():
        print(f"    {x.abertura:14s} {x.data_base} {x.situacao:22s} dif {x.diferenca_pct:8.3f}%"
              f"{'  ALERTA' if x.alerta else ''}")
    print(f"  perfil gravado em {r.arquivo}")


def _mercado(a) -> int:
    carregar_config(a.config)
    ctx = _contexto(a)
    falhas: list[str] = []
    dme = Path(a.dados_mercado)

    try:
        if a.gerar_catalogo:
            snapshot.verificar_janela()
            n = len(macro_ext.gerar_catalogo(dme / "catalog" / "indicators.yaml", dme / "data" / "export"))
            print(f"catálogo do macro externo gerado com {n} séries")
        snap = kmv.snapshot_kmv(ctx, Path(a.kmv))
        historico, cad = kmv.coletar(ctx, snap)
        imprimir_kmv(kmv.resumo(historico), kmv.cobertura_depara(cad))
    except ErroColeta as exc:
        snap, cad = None, None
        falhas.append(f"KMV: {exc}")
    falhas += cotahist_hist.coletar(ctx)
    if cad is not None:
        try:
            m, idx, conf = retornos.coletar(ctx, snap, cad)
            imprimir_cotahist(conf, m)
            print(f"Retornos setoriais ({idx.mes.min()} a {idx.mes.max()}); companhias com retorno no ano:")
            tab = retornos.resumo(m, idx)
            print("    " + tab.to_string().replace("\n", "\n    "))
        except ErroColeta as exc:
            falhas.append(f"retornos: {exc}")
    try:
        dados, avisos = anbima.coletar(ctx, snap)
        falhas += avisos
        r = anbima.resumo(dados["spreads"])
        print(f"ANBIMA: {r['datas']} datas desde {r['inicio']}; em {r['data']}: {r['papeis_com_spread']} debêntures "
              f"com spread, {r['com_cnpj']} ligadas a CNPJ ({r['emissores']} emissores)")
    except ErroColeta as exc:
        falhas.append(f"ANBIMA: {exc}")
    try:
        d = macro_ext.coletar(ctx, dme)
        print(f"Macro externo: {d.id.nunique()} séries")
        for x in macro_ext.resumo(d).itertuples():
            marca = " [risco-país principal]" if x.papel else ""
            marca += " [descontinuado]" if x.status == "descontinuado" else ""
            print(f"    {x.Index:10s} {x.inicio:%Y-%m-%d} a {x.fim:%Y-%m-%d} ({x.n}){marca}")
    except ErroColeta as exc:
        falhas.append(f"macro externo: {exc}")
    for f in falhas:
        print(f"FALHA: {f}")
    return 1 if falhas else 0


def _snapshot_cvm(ctx: Contexto, origem: Path) -> tuple[Path, list[str]]:
    """Snapshot do KMV já no cache, com a base de eventos atualizada; sem snapshot, copia tudo."""
    snap = Path(ctx.dir) / "snapshot_kmv"
    if not any(snap.glob("COTAHIST_*.parquet")):
        snap = kmv.snapshot_kmv(ctx, origem)
    if not ctx.offline:
        try:
            snapshot.copiar(ctx, "kmv", origem, eventos.ARQUIVOS_KMV, eventos.OBRIGATORIOS_KMV)
        except ErroColeta as exc:
            return snap, [f"eventos do KMV não atualizados: {exc}"]
    return snap, []


def _cvm(a) -> int:
    carregar_config(a.config)
    ctx = _contexto(a)
    falhas = cvm.coletar(ctx) + cotahist_hist.coletar(ctx)
    try:
        r = cvm.resumo_cadastro(ctx.ler(cvm.FONTE, "cadastro"))
        print(f"Cadastro CVM: {r['companhias']} companhias ({r['ativas']} ativas, {r['canceladas']} canceladas, "
              f"{r['suspensas']} suspensas)")
        snap, avisos = _snapshot_cvm(ctx, Path(a.kmv))
        falhas += avisos
        cad = kmv.cadastro(snap)
        ctx.salvar(cad, "kmv", "cadastro", snap.as_posix(), cad.data_referencia.max())
        if not ctx.caminho("kmv", "edf_historico").is_file():
            kmv.coletar(ctx, snap)

        lig, rev, cob = ligacao.coletar(ctx, a.semelhanca_minima)
        imprimir_ligacao(lig, rev, cob)
        m, _, conf = retornos.coletar(ctx, snap, cad)
        print("Ações em circulação: % das companhias-mês por origem do peso")
        _tabela(retornos.cobertura_acoes(m))
        print("Companhias com retorno por seção CNAE, sem (antes) e com (depois) as canceladas:")
        _tabela(conf["comparacao"].reset_index())
        d, avisos = eventos.coletar(ctx, snap)
        falhas += avisos
        imprimir_eventos(eventos.resumo(d, len(ctx.ler(eventos.FONTE, "kmv_descartados"))))
    except ErroColeta as exc:
        falhas.append(str(exc))
    for f in falhas:
        print(f"FALHA: {f}")
    return 1 if falhas else 0


def _tabela(t, indice: bool = False) -> None:
    print("    " + t.to_string(index=indice, float_format=lambda v: f"{v:.3f}").replace("\n", "\n    "))


def imprimir_ligacao(lig, rev, cob) -> None:
    regras = ", ".join(f"{k}={v}" for k, v in lig.regra.value_counts().items())
    print(f"Ligação ticker -> CNPJ: {lig.cnpj_raiz.notna().sum()} de {len(lig)} papéis ({regras})")
    if len(rev):
        print("    lista de revisão: " + ", ".join(f"{k}={v}" for k, v in rev.decisao.value_counts().items()))
    _tabela(cob)


def imprimir_eventos(r: dict) -> None:
    print(f"Eventos de default desde {eventos.INICIO_RELATORIO}: {r['eventos']} ({r['companhias']} companhias; "
          f"{r['antes_de_2004']} anteriores fora da contagem)")
    _tabela(r["por_tipo_ano"], True)
    print("    conciliação CVM x KMV:")
    _tabela(r["conciliacao"], True)
    print(f"    nos {r['conciliacao'].get('ambas', {}).get('total', 0)} comuns, KMV - CVM: mediana "
          f"{r['dif_dias_mediana']:.0f} dias; {r['dif_acima_90']} diferem mais de 90 dias; "
          f"{r['descartados_kmv']} documentos do KMV descartados pelo texto")
    print(f"    com EDF antes do evento: {r['com_edf']}; com EDF um ano antes: {r['com_edf_12m']}, "
          f"mediana {100 * r['mediana_edf_12m']:.3f}%")
    for rotulo, chave in (("fora da estimação do mapa DD->EDF", "fora_da_estimacao"),
                          ("sem rotular observação do painel do mapa", "fora_sem_rotulo")):
        x = r.get(chave) or {}
        if x:
            print(f"    {rotulo}: {sum(x.values())} (" + ", ".join(f"{k}={v}" for k, v in x.items()) + ")")


def imprimir_cotahist(c: dict, m) -> None:
    if not c["anos"]:
        print("COTAHIST: sem histórico próprio no cache")
        return
    print(f"COTAHIST: {c['anos'][0]} a {c['anos'][-1]}, {c['papeis']} papéis ({c['acoes_units']} ações/units)")
    e = c["emenda"]
    print(f"    emenda B3 x KMV: {e['datas_comuns']} datas comuns, {e['pares_comuns']} pares papel x data; "
          f"{e['precos_diferentes']} preços diferentes, {e['so_prismo']} só na B3, {e['so_kmv']} só no KMV")
    n = retornos.neutralizados_por_ano(m)
    print("    saltos neutralizados por ano: " + ", ".join(f"{a}={v}" for a, v in n.items()))


def imprimir_kmv(r: dict, c: dict) -> None:
    print(f"KMV: {r['companhias_com_edf']} companhias com EDF em {r['data']} ({r['datas_com_edf']} datas com EDF)")
    print("    marcas entre as com EDF: " + ", ".join(f"{k}={v}" for k, v in r["marcas"].items()))
    print("    marcas em toda a rodada: " + ", ".join(f"{k}={v}" for k, v in r["marcas_todas"].items()))
    print(f"    de-para B3→CNAE: {c['pct_companhias']:.3f}% de {c['companhias']} companhias, "
          f"{c['pct_valor_mercado']:.3f}% do valor de mercado ({c['ambiguas']} em subsetor ambíguo)")
    print(f"    sem valor de mercado: {c['sem_valor_mercado']} companhias ({c['nao_mapeadas_sem_valor']} delas não mapeadas)")


def _inventario(a) -> int:
    try:
        d, outras = inventario.inventariar(Path(a.irmas) if a.irmas else None)
    except ErroColeta as exc:
        print(f"ERRO: {exc}")
        return 1
    md, csv = inventario.gravar(d, outras, Path(a.saida) if a.saida else None)
    print(f"Inventário: {len(d)} arquivos em {d.repo.nunique()} repositórios; {len(outras)} outras pastas só contadas")
    _tabela(inventario.resumo_por_repo(d))
    print(f"  gravado em {md} e {csv}")
    return 0


def _reaproveitamento(a) -> int:
    cfg = carregar_config(a.config)
    feitos, erros = reaproveitamento.executar(_contexto(a), cfg.cnpj_banco, a.ate)
    for nome, texto in feitos.items():
        print(f"{nome}: {texto}")
    for e in erros:
        print(f"FALHA: {e}")
    return 1 if erros else 0


def _dre(a) -> int:
    cfg = carregar_config(a.config)
    ctx = _contexto(a)
    try:
        for c, d in dre.coletar(ctx, a.cnpj or [cfg.cnpj_banco], ifdata.ultimo_disponivel(ctx, ifdata.anomes_de(date.today()))).items():
            am = int(d.anomes.iloc[-1])
            print(f"{c}: {len(d)} trimestres ({d.anomes.iloc[0]} a {am}); despesa de provisão dos últimos 4: R$ {dre.quatro_trimestres(d, am) / 1e6:,.3f} mi "
                  f"(com outras operações de concessão: {dre.quatro_trimestres(d, am, coluna='despesa_ampla') / 1e6:,.3f} mi)")
    except ErroColeta as exc:
        print(f"ERRO: {exc}")
        return 1
    return 0


def _status(a) -> int:
    raiz = Path(a.dir)
    manifestos = sorted(raiz.rglob("*.manifest.json"))
    if not manifestos:
        print(f"cache vazio em {raiz}")
    fontes: dict[str, list[dict]] = {}
    for m in manifestos:
        fontes.setdefault(m.parent.name, []).append(json.loads(m.read_text(encoding="utf-8")))
    for fonte, itens in fontes.items():
        datas = sorted({i["data_base"] for i in itens})
        print(f"{fonte}: {len(itens)} arquivos, {sum(i['n_linhas'] for i in itens)} linhas, "
              f"coletado até {max(i['coletado_em'] for i in itens)}")
        print(f"  datas-base: {', '.join(datas)}")
    for p in sorted((raiz / "perfis").glob("*.json")):
        print(f"perfil: {p.name}")
    for linha in retornos.status_ano_corrente(Contexto(raiz, offline=True)):
        print(linha)
    print("correções manuais ativas:")
    for nome, itens in correcoes.ativas().items():
        print(f"  {nome}: {len(itens)}")
        for x in itens:
            print(f"    {x}")
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    ap = argparse.ArgumentParser(prog="python -m prismo.coleta", description="PRISMO — coleta de dados públicos")
    comum = argparse.ArgumentParser(add_help=False)
    comum.add_argument("--dir", default=str(DIR_PUBLICOS), help="pasta do cache")
    comum.add_argument("--offline", action="store_true", help="só lê do cache")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bcb", parents=[comum], help="IF.data + SCR.data + SGS + Focus")
    b.add_argument("--config", required=True)
    b.add_argument("--forcar", action="store_true", help="rebaixa mesmo o que está em cache")
    b.set_defaults(f=_bcb)
    p = sub.add_parser("perfil", parents=[comum], help="gera o perfil real do banco")
    p.add_argument("--config", required=True)
    p.add_argument("--cnpj", help="raiz do CNPJ (substitui a do config)")
    p.set_defaults(f=_perfil)
    m = sub.add_parser("mercado", parents=[comum], help="KMV, retornos setoriais, ANBIMA e macro externo")
    m.add_argument("--config", required=True)
    m.add_argument("--forcar", action="store_true", help="rebaixa mesmo o que está em cache")
    m.add_argument("--kmv", default=str(snapshot.DIR_KMV), help="repositório KMV (somente leitura)")
    m.add_argument("--dados-mercado", default=str(snapshot.DIR_DADOS_MERCADO),
                   help="repositório DadosMercadoEstr (somente leitura)")
    m.add_argument("--gerar-catalogo", action="store_true", help="regera o catálogo do macro externo")
    m.set_defaults(f=_mercado)
    v = sub.add_parser("cvm", parents=[comum], help="cadastro CVM, ligação ticker-CNPJ, retornos e eventos de default")
    v.add_argument("--config", required=True)
    v.add_argument("--forcar", action="store_true", help="rebaixa mesmo o que está em cache")
    v.add_argument("--kmv", default=str(snapshot.DIR_KMV), help="repositório KMV (somente leitura)")
    v.add_argument("--semelhanca-minima", type=float, default=ligacao.SEMELHANCA_MINIMA,
                   help="limite para ligar papel a companhia por nome aproximado")
    v.set_defaults(f=_cvm)
    i = sub.add_parser("inventario", help="inventaria os arquivos de dados das pastas irmãs (somente leitura)")
    i.add_argument("--irmas", help="pasta que contém os repositórios (padrão: a pasta mãe do PRISMO)")
    i.add_argument("--saida", help="pasta de destino (padrão: docs/)")
    i.set_defaults(f=_inventario)
    r = sub.add_parser("reaproveitamento", parents=[comum], help="itens B1–B6: dados dos projetos irmãos")
    r.add_argument("--config", required=True)
    r.add_argument("--ate", type=int, help="último trimestre (YYYYMM) de capital e fator")
    r.set_defaults(f=_reaproveitamento)
    e = sub.add_parser("dre", parents=[comum], help="despesa de provisão da DRE trimestral do IF.data")
    e.add_argument("--config", required=True)
    e.add_argument("--cnpj", nargs="+", help="raízes de CNPJ (substituem a do config)")
    e.set_defaults(f=_dre)
    s = sub.add_parser("status", parents=[comum], help="lista o cache e as datas-base")
    s.set_defaults(f=_status)
    a = ap.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    raise SystemExit(main())
