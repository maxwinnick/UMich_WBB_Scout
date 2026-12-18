---
description: Start (or stop / check) the local WBB Scout web app and print its URL.
argument-hint: "[start|stop|status]"
---

Call the `dashboard` tool from the `wbb-scout` MCP server with `action` = "$ARGUMENTS" (use "start" if empty).
Relay its output: the URL to open (normally http://localhost:5173), or why it failed. The first start installs the web
app's dependencies and can take a few minutes; the first page load builds caches (~1 min). If the tool reports that
Node.js is missing, tell the user to install Node 20+ (`brew install node`). Mention `/wbb-scout:wbb-dashboard stop` to shut it down.
