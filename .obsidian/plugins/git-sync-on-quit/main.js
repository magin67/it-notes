const { Plugin, MarkdownView, Notice } = require("obsidian");
const { execFileSync, spawn } = require("child_process");
const fs = require("fs");
const path = require("path");

module.exports = class GitSyncOnQuit extends Plugin {
    onload() {
        const cwd = this.app.vault.adapter.getBasePath();
        const script = path.join(cwd, this.manifest.dir, "sync.sh");
        const shell = process.platform === "win32"
            ? path.join(process.env.ProgramFiles, "Git", "bin", "sh.exe")
            : "/bin/sh";
        const options = { cwd, windowsHide: true };
        try {
            const gitDir = execFileSync("git", ["rev-parse", "--absolute-git-dir"],
                { ...options, encoding: "utf8", timeout: 3000 }).trim();
            const file = path.join(gitDir, "obsidian-quit-status");
            if (fs.existsSync(file) && fs.readFileSync(file, "utf8").trim() !== "ok") {
                new Notice("Git: синхронизация при закрытии ещё не подтверждена. Проверьте Git: Commit-and-sync.", 10000);
            }
        } catch (error) {
            console.error("Git Sync on Quit", error);
        }

        this.registerEvent(this.app.workspace.on("quit", tasks => {
            const git = this.app.plugins.getPlugin("obsidian-git");
            if (!git || git.localStorage?.getPausedAutomatics?.() || git.localStorage?.getPluginDisabled?.()) return;
            if (git.settings.disablePush || git.settings.autoCommitOnlyStaged || git.state?.mergeInProgress) return;

            const saves = [];
            this.app.workspace.iterateAllLeaves(leaf => {
                if (leaf.view instanceof MarkdownView) saves.push(leaf.view.save());
            });
            tasks.addPromise(Promise.all(saves).then(() => new Promise((resolve, reject) => {
                // Obsidian may terminate before a network round trip completes.
                const worker = spawn(shell, [script], {
                    ...options, detached: true, stdio: "ignore",
                    env: { ...process.env, GIT_TERMINAL_PROMPT: "0", GCM_INTERACTIVE: "never" }
                });
                worker.once("error", reject);
                worker.once("spawn", () => {
                    worker.unref();
                    resolve();
                });
            })).catch(error => console.error("Git Sync on Quit", error)));
        }));
    }
};
