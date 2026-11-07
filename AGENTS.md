# ChemAI development tools

Read `Codex.md` for the project overview. Follow the user's explicit task scope.

The requested third-party tools are installed for Codex:

- OpenSpec: use `$openspec-propose` (the Codex equivalent of `/opsx:propose`).
- Gstack QA: use `$qa` (the installed skill's actual name, equivalent to `/qa`).
- Matt Pocock review: use `$mattpocock-skills:code-review` through the installed plugin.

Before running OpenSpec, Bun, npm, or Gstack shell commands in PowerShell, load
the project's portable tools into that shell process:

```powershell
. .\.tools\env.ps1
```

From a subdirectory, use the absolute path
`G:\AGI\A-ChemAI-mvp\.tools\env.ps1` instead. This changes only the current
process environment; the user-wide PATH was not modified.

Sources and installation/verification utilities live in `.tools/`.
Do not treat the extracted upstream repositories there as ChemAI application code.
