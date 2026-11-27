# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Report privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**. Include:

- what is affected (endpoint, tool, file) and the version or commit;
- steps to reproduce, or a proof of concept;
- the impact you expect (data exposure, approval bypass, code execution, ...).

You should get a first reply within 7 days. Please give us a reasonable time to release a fix before disclosing the
issue publicly. Reporters are credited in the release notes unless they prefer not to be.

## Supported versions

AgentOS is pre-1.0. Only the latest commit on `main` and the latest release receive security fixes.

## Scope

Especially interesting:

- one user reaching another user's conversations, memory, uploads or Google tokens;
- a side-effecting tool (send email, create event, save memory) acting without an approval;
- prompt injection through tool output (email, web pages, PDFs) that leads to an action or data leak;
- in desktop mode: reaching the local API without the local token, or through a non-localhost `Host`;
- one-time codes reaching the language model.

Known, documented limitations are out of scope until they are listed as fixed: the code interpreter is not a full
sandbox (keep `ENABLE_CODE_INTERPRETER` off on shared servers), and refresh tokens / server-side logout are not
implemented yet. See [docs/SECURITY.md](docs/SECURITY.md) for the security model and [README](README.md#known-limitations).
