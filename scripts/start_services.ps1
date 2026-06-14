$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Import-WindowsEnv {
    param([string]$Name)

    if ([Environment]::GetEnvironmentVariable($Name, "Process")) {
        return
    }

    $Value = [Environment]::GetEnvironmentVariable($Name, "User")
    if (-not $Value) {
        $Value = [Environment]::GetEnvironmentVariable($Name, "Machine")
    }
    if ($Value) {
        [Environment]::SetEnvironmentVariable($Name, $Value, "Process")
    }
}

"IT_AGENT_ROUTER_API_KEY",
"OPENAI_API_KEY",
"IT_AGENT_ROUTER_BASE_URL",
"OPENAI_BASE_URL",
"IT_AGENT_ROUTER_MODEL",
"IT_AGENT_ROUTER_TEMPERATURE",
"IT_AGENT_ROUTER_TIMEOUT",
"MYSQL_HOST",
"MYSQL_PORT",
"MYSQL_USER",
"MYSQL_PASSWORD",
"MYSQL_DATABASE",
"IT_AGENT_API_TOKEN" | ForEach-Object { Import-WindowsEnv $_ }

$Python = $env:PYTHON_EXE
if (-not $Python) {
    $Python = "python"
}

& $Python init_db.py

if (-not $env:IT_AGENT_ROUTER_API_KEY -and -not $env:OPENAI_API_KEY) {
    Write-Warning "LLM Router API key is not set. Set IT_AGENT_ROUTER_API_KEY or OPENAI_API_KEY before starting route_agent.py."
}

Start-Process powershell -WindowStyle Hidden -ArgumentList "-NoExit", "-Command", "cd '$ProjectRoot'; & '$Python' employee_mcp_server.py"
Start-Process powershell -WindowStyle Hidden -ArgumentList "-NoExit", "-Command", "cd '$ProjectRoot'; & '$Python' knowledge_mcp_server.py"
Start-Process powershell -WindowStyle Hidden -ArgumentList "-NoExit", "-Command", "cd '$ProjectRoot'; & '$Python' ticket_mcp_server.py"
Start-Sleep -Seconds 2
Start-Process powershell -WindowStyle Hidden -ArgumentList "-NoExit", "-Command", "cd '$ProjectRoot'; & '$Python' route_agent.py"
Start-Sleep -Seconds 2
Start-Process powershell -WindowStyle Hidden -ArgumentList "-NoExit", "-Command", "cd '$ProjectRoot'; & '$Python' api_server.py"

Write-Host "Started services:"
Write-Host "  Employee MCP:  http://localhost:6611"
Write-Host "  Knowledge MCP: http://localhost:6612"
Write-Host "  Ticket MCP:    http://localhost:6613"
Write-Host "  Route Agent:   http://localhost:6602"
Write-Host "  API / UI:      http://localhost:6500"
