/** Notices shown by the operating system while Mango's own page is out of sight. */
const WANTED = "mango.desktop";

const supported = "Notification" in window;

export type DesktopState = "ON" | "OFF" | "BLOCKED" | "UNSUPPORTED";

export function desktopState(): DesktopState {
  if (!supported) return "UNSUPPORTED";
  if (Notification.permission === "denied") return "BLOCKED";
  return Notification.permission === "granted" && localStorage.getItem(WANTED) ? "ON" : "OFF";
}

/** Turns them on or off. The browser asks for permission the first time. */
export async function setDesktop(wanted: boolean): Promise<DesktopState> {
  if (!wanted) localStorage.removeItem(WANTED);
  else if (supported && (await Notification.requestPermission()) === "granted") localStorage.setItem(WANTED, "yes");
  return desktopState();
}

export function showOnDesktop(texts: string[]) {
  if (desktopState() !== "ON" || (!document.hidden && document.hasFocus())) return;
  const body = texts.join("\n");
  try {
    // The tag keeps two open pages from showing the same thing twice.
    const shown = new Notification("Mango", { body, tag: body });
    shown.onclick = () => {
      window.focus();
      shown.close();
    };
  } catch {
    // Some phones only allow this in other ways. The page still shows the notice.
  }
}
