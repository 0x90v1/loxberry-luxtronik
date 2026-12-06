(() => {
    const token = document.querySelector("#api-token");
    const notice = document.querySelector("#token-notice");
    const toggle = document.querySelector("#show-token");
    const copy = document.querySelector("#copy-token");

    function updateButtons() {
        toggle.disabled = !token.value;
        copy.disabled = !token.value;
    }

    document.querySelector("#generate-token").addEventListener("click", () => {
        const bytes = crypto.getRandomValues(new Uint8Array(32));
        token.value = btoa(String.fromCharCode(...bytes))
            .replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
        token.type = "password";
        toggle.textContent = "Anzeigen";
        notice.textContent = "Neuer Token erzeugt. Erst beim Speichern wird er übernommen.";
        updateButtons();
    });

    token.addEventListener("input", updateButtons);
    toggle.addEventListener("click", () => {
        const show = token.type === "password";
        token.type = show ? "text" : "password";
        toggle.textContent = show ? "Ausblenden" : "Anzeigen";
    });

    copy.addEventListener("click", async () => {
        try {
            await navigator.clipboard.writeText(token.value);
            notice.textContent = "Token kopiert.";
        } catch {
            token.type = "text";
            toggle.textContent = "Ausblenden";
            token.focus();
            token.select();
            notice.textContent = "Token ausgewählt. Strg+C kopiert ihn.";
        }
    });

    updateButtons();
})();
