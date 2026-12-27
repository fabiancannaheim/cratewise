<script lang="ts">
  // "Open a friend's file": the button, the file chooser behind it, and reading the file.
  import { FolderOpen } from '@lucide/svelte'
  import { FILE_END, openFriendFile } from '../lib/friends.svelte'

  let { primary = false, onread }: { primary?: boolean; onread: (friend: number) => void } = $props()
  let input: HTMLInputElement
  let reading = $state(false)

  async function chosen() {
    const file = input.files?.[0]
    input.value = '' // the same file can be chosen again
    if (!file) return
    reading = true
    const friend = await openFriendFile(file)
    reading = false
    if (friend !== null) onread(friend)
  }
</script>

<input type="file" accept={FILE_END} bind:this={input} onchange={chosen} aria-label="A friend's library file" tabindex="-1" class="sr-only" />
<button class={['big', { primary }]} disabled={reading} onclick={() => input.click()}><FolderOpen size={18} /> {reading ? 'Reading…' : "Open a friend's file…"}</button>
