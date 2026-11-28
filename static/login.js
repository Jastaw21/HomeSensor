const msg = document.getElementById("msg");

// already logged in? skip the form
fetch("/auth/me").then(r => {
    if (r.ok) location.replace("/");
});

document.getElementById("form").addEventListener("submit", async e => {
    e.preventDefault();
    console.log("login");
    msg.textContent = "";
    const d = Object.fromEntries(new FormData(e.target));
    try {
        const r = await fetch("/auth/login", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(d),
        });
        if (r.status === 401) throw new Error("Invalid username or password");
        if (!r.ok) throw new Error(`Error ${r.status}`);
        location.replace("/");
    } catch (err) {
        msg.textContent = err.message;
    }
});