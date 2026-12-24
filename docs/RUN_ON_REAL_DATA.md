# Run the Ridge vs neural net comparison on real data

Needs: the API container running with at least 7 days of PM2.5 and weather stored for each district.

1. Check history first (any district with "ready": false is skipped by the report):
```
curl.exe "http://localhost:8000/coverage/1"
```

2. Run the full report inside the container (writes /app/results/report.md and report.json):
```
docker compose exec api python scripts/compare_nn_ridge.py --all
```

3. Copy the files to the host:
```
docker compose cp api:/app/results/report.md .
docker compose cp api:/app/results/report.json .
```

4. Send `report.md` (and `report.json` if possible). The table has, per district and horizon:
Ridge MAE, neural net MAE (3-seed average), seed spread, the difference NN minus Ridge with its 95% CI, a verdict, and the persistence and climatology baselines.

How to read it:
- Negative difference: the neural net has the lower error.
- If the CI contains 0, the difference is not clear and should be reported as "no clear difference".
- Do not tune the network on these test rows. The test split is the last 30% of time and is used only for the report.
