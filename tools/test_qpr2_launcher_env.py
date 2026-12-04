"""A run started from PowerShell gets the launcher's saved settings.

December 1: `rebuild-and-run.ps1 -X2Off All` run directly lost render scale
5, 16:9, D3D present and the audio and pad settings, because only the
launcher exported them. `Launcher.ps1 -PrintGameEnv` now prints what the
launcher would export (Get-GameEnv: only values the player changed) and exits
before its UI; rebuild-and-run.ps1 applies that over the profile unless
-NoLauncherSettings, keeps any value already in the environment (so a run the
launcher starts is unchanged), and records the names in run.json.

PowerShell does not run here, so this checks the source.
"""
from pathlib import Path

root = Path(__file__).resolve().parents[1]
launcher = (root / 'launcher/Launcher.ps1').read_text()
script = (root / 'rebuild-and-run.ps1').read_text()
checks = 0


def need(ok, what):
    global checks
    if not ok:
        raise SystemExit('FAIL: ' + what)
    checks += 1


params = launcher[launcher.index('param('):launcher.index(')', launcher.index('param('))]
need('[switch]$PrintGameEnv' in params, 'launcher takes -PrintGameEnv')
at = launcher.index('if ($PrintGameEnv) {')
need(launcher.index('function Get-GameEnv($s)') < at and launcher.index('function Get-Settings') < at,
     'prints after the settings functions exist')
need(at < launcher.index('# ---------------------------------------------------------------- startup'),
     'exits before the UI starts')
block = launcher[at:launcher.index('}', launcher.index('exit 0', at))]
need('Get-GameEnv (Get-Settings)' in block and 'ConvertTo-Json -Compress' in block and 'exit 0' in block,
     'one JSON line of the exported settings, then exit')

need('[switch]$NoLauncherSettings' in script, 'rebuild-and-run can opt out')
apply_at = script.index('if (-not $NoLauncherSettings) {')
need(apply_at < script.index('foreach ($name in $x2Variables) { $settings[$name] = "0" }'),
     'launcher values go in before the X2 set, which still wins')
env_loop = script.index('$previous[$name] = [Environment]::GetEnvironmentVariable($name)')
need(apply_at < env_loop, 'applied before the environment is set')
apply = script[apply_at:script.index('$manifest["launcher_settings"]')]
need('-PrintGameEnv' in apply and '-Root $root' in apply and 'ConvertFrom-Json' in apply, 'reads the launcher')
need('$settings[$property.Name] = [string]$property.Value' in apply, 'launcher value replaces the profile value')
need('Test-Path -LiteralPath $launcherSaved' in apply, 'nothing to do without saved settings')
need('Write-Warning' in apply, 'says so when it cannot read them')
need('$manifest["launcher_settings"] = $launcherApplied' in script, 'run.json records which were applied')
# A value already in the environment (the launcher's own export) still wins.
need('if ($null -eq $previous[$name] -or' in script, 'environment still wins over settings')
print(f'PASS: launcher settings reach PowerShell runs ({checks} checks)')
