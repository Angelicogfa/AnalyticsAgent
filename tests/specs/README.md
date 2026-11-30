# Testes de Cenários Aceitos por SPEC (`tests/specs/<SPEC-ID>/phase_<pid>/`)

- Escritos **somente** pelo `governance-critic` (skill `bdd-test-scaffolding`) durante `PHASE_TEST_SCAFFOLD`.
- Congelados por SHA-256 no `state.json` da SPEC; qualquer alteração posterior reprova a fase.
- Isolados por SPEC: duas SPECs com a mesma fase nunca compartilham diretório nem hash.
- No `pytest` geral (CI) entram apenas fases concluídas (regressão permanente); veja `conftest.py`.
