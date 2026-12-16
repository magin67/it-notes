const { Plugin, MarkdownView, Notice } = require("obsidian");

module.exports = class GitSyncOnQuit extends Plugin {
    onload() {
        const pending = "git-sync-on-quit:pending";
        if (this.app.loadLocalStorage(pending)) {
            new Notice("Git: прошлую синхронизацию при закрытии не удалось подтвердить. Проверьте Git: Commit-and-sync.", 10000);
        }

        this.registerEvent(this.app.workspace.on("quit", tasks => {
            const git = this.app.plugins.getPlugin("obsidian-git");
            if (!git || git.localStorage?.getPausedAutomatics?.() || git.localStorage?.getPluginDisabled?.()) return;

            this.app.saveLocalStorage(pending, true);
            tasks.addPromise(this.sync(git).then(() => {
                this.app.saveLocalStorage(pending, null);
            }).catch(error => {
                console.error("Git sync on quit", error);
            }));
        }));
    }

    async sync(git) {
        const saves = [];
        this.app.workspace.iterateAllLeaves(leaf => {
            if (leaf.view instanceof MarkdownView) saves.push(leaf.view.save());
        });
        await Promise.all(saves);

        // Startup pull and periodic backups use this same queue.
        if (!git.gitReady || git.state?.mergeInProgress) throw new Error("Git is not ready");
        const actions = git.gitActions ?? git;
        const finished = await new Promise(resolve => {
            git.promiseQueue.addTask(async () => {
                await actions.commitAndSync({ fromAutoBackup: true });
                return true;
            }, resolve);
        });
        if (!finished || git.state?.offlineMode || git.state?.mergeInProgress) {
            throw new Error("Git sync incomplete");
        }
    }
};
