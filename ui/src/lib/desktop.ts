/** The desktop app's own window (desktop/). In a normal browser none of this exists. */
type Internals = { invoke: (command: string, args?: Record<string, unknown>) => Promise<unknown> }

const internals = (window as unknown as { __TAURI_INTERNALS__?: Internals }).__TAURI_INTERNALS__

export const inDesktopApp = !!internals

/** The system's folder dialog. Null when the user cancels. */
export async function pickFolder(start: string | null): Promise<string | null> {
  return (await internals!.invoke('pick_folder', { start })) as string | null
}
