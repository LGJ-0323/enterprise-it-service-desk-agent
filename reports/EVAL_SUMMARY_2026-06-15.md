# Evaluation Summary (2026-06-15)

This report records the latest 100-case offline evaluation for the enterprise IT service desk agent.

## Environment

- Python: `D:\Anaconda3\envs\agent_new\python.exe`
- Database: `company_it_problem` on local MySQL
- Evaluation script: `scripts/evaluate_requests.py`
- Dataset: `data/eval_requests_100.py`

## Commands

```powershell
$env:PYTHONPATH='E:\workplace\enterprise_it_service_desk_agent'
$env:MYSQL_HOST='localhost'
$env:MYSQL_PORT='3306'
$env:MYSQL_USER='root'
$env:MYSQL_PASSWORD='***'
$env:MYSQL_DATABASE='company_it_problem'
D:\Anaconda3\envs\agent_new\python.exe -m unittest tests.test_workflow
D:\Anaconda3\envs\agent_new\python.exe scripts\evaluate_requests.py
```

## Results

- Total cases: `100`
- Success cases: `100`
- Error cases: `0`
- Intent accuracy: `86.0%`
- Router category accuracy: `90.0%`
- Router joint accuracy: `86.0%`
- Ticket decision accuracy: `88.0%`
- Self-service accuracy: `87.0%`
- Knowledge base Top-1 hit rate: `78.05%`
- Auto-handle ratio: `84.0%`
- Average response time: `2235.01 ms`

## Included Artifacts

- `reports/eval_results_2026-06-15.json`
- `reports/eval_results_2026-06-15.csv`

## Notes

- This run includes the router guardrail refinements and the repaired tool layer used by the workflow and evaluation script.
- The `work/` directory remains ignored; the files in `reports/` are the commit-safe copies for Git tracking.
