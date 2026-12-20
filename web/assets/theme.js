// Runs before the page draws, so a chosen theme never flashes the other one.
// No choice saved: the page follows the system setting.
try {
  const theme = localStorage.getItem("plumb:theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch {
  /* storage blocked: follow the system */
}

// Fonts are optional. A slow or blocked font host must never delay the app.
const fonts = document.createElement("link");
fonts.rel = "stylesheet";
fonts.href = "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Atkinson+Hyperlegible+Mono:wght@400;600&display=swap";
document.head.append(fonts);
