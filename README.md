# Doomsday ticket watcher

Checks Star Cineplex (through the Ki Chole API) every minute for Avengers: Doomsday shows
at SKS Tower, Military Museum, Shimanto Shambhar and Sony Square, and sends a push
to the ntfy app the moment tickets go on sale.

- On a PC: double-click `start_watcher.bat`
- On GitHub: `.github/workflows/watch.yml` runs it back to back, 12 minutes at a time.
  Needs the repo secret `NTFY_TOPIC`.

To stop the GitHub backup after you have your tickets: Actions tab > Doomsday ticket watcher > "..." > Disable workflow.
