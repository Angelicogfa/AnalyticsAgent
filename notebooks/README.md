# Notebooks (`notebooks/`)

Na v2.2, **Jupyter Notebook (`.ipynb`) é o entregável padrão** de demandas de Ciência de Dados, Analytics,
Estatística e Modelagem Preditiva (salvo escolha explícita por `.py`).

- **Entregáveis governados:** `notebooks/<SPEC-ID>/<Pn>_<slug>.ipynb`, com as seções narrativas obrigatórias
  *Contexto + `KB-NNN`*, *Diagnóstico de Dados*, *Modelagem/Análise*, *Validação/Gráficos* e *Conclusões*, exportando
  `outputs/<SPEC-ID>/<Pn>_metrics.json`.
- **Determinismo:** o notebook deve respeitar `ANALYTICS_TEST_MODE=1` (seed fixa / amostra controlada) e passar em
  `uv run .agents/skills/statistical-diagnostics-runner/scripts/verify_notebook.py <nb> --fresh-kernel --timeout 300`.
- **Leakage:** `uv run .agents/skills/ml-leakage-and-oot-guard/scripts/check_leakage.py <nb>` (IPython magics são sanitizadas).
- **Exploração ad-hoc** (fora de SPEC) pode ficar em `notebooks/scratch/`, sem valor de entrega.
- **Produtização:** quando houver fase de serving, o `mlops-engineer` extrai a lógica estável para
  `src/data_products/mlops/*.py`, mantendo o `.ipynb` como artefato auditável.
- **Privacidade:** jamais commite dados pessoais em células de saída (`scan_pii_outputs.py` quando `lgpd: true`).
