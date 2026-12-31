// Some programs that show web pages forbid them to remember anything, and only asking is an
// error there. The picture has nothing to remember: then it asks an empty memory.
try {
  localStorage.getItem('')
} catch {
  const empty = { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {}, key: () => null, length: 0 }
  Object.defineProperty(window, 'localStorage', { value: empty })
}
export {}
