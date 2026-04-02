# Publishing This Snapshot

This directory is intended to be publishable as its own standalone repository.

## 1. Start from this directory only

If this snapshot currently lives inside a larger private workspace, publish from
this directory as its own repository.

Do not publish from a parent folder that also contains unrelated private
projects.

## 2. Keep local-only files local

The following should remain local and should not be committed:

- `.env`
- `.env.local`
- `.env.openai.local`
- `market/runtime/...`
- `docs/alpha-catalog-summary.md`
- `docs/alpha-case-summary-*.md`
- `.DS_Store`

## 3. Create a standalone Git repository

Example:

```bash
cd quant-research-operating-system-alpha-runnable-core
git init
git add .
git commit -m "Initial public release"
```

If you already have a dedicated remote repository, add it and push:

```bash
git remote add origin <your-github-repo-url>
git branch -M main
git push -u origin main
```

## 4. Double-check before pushing

Review the exact files that will be published:

```bash
git status --short
```

You should not see runtime artifacts, local env files, or OS-generated junk.

## 5. Set the GitHub repository public

After the first push, change the repository visibility to `Public` in GitHub
settings when you are satisfied with the contents.
