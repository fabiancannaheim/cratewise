/** The desktop app's own window (desktop/). In a normal browser none of this exists. */
type Internals = { invoke: (command: string, args?: Record<string, unknown>) => Promise<unknown> }

const internals = (window as unknown as { __TAURI_INTERNALS__?: Internals }).__TAURI_INTERNALS__

export const inDesktopApp = !!internals

export type UpdateInfo = { possible: boolean; current: string; version: string | null; notes: string | null }

export const checkForUpdate = () => internals!.invoke('update_check') as Promise<UpdateInfo>
/** Downloads, checks and installs; the program restarts. Rejects with a sentence. */
export const installUpdate = () => internals!.invoke('update_install') as Promise<void>

/** The system's folder dialog. Null when the user cancels. */
export async function pickFolder(start: string | null): Promise<string | null> {
  return (await internals!.invoke('pick_folder', { start })) as string | null
}

/** Starts dragging a file out of the window, into Ableton or a folder. As a copy, never a move. */
export const dragFile = (path: string) => internals!.invoke('drag_file', { path }) as Promise<void>
