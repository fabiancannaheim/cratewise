// `SLOW=1 npx playwright test --project flows`: every answer of the program comes 0.2 to 1.2 seconds
// late, and not always in the order it was asked for. Finds pages that show or change the wrong
// thing on a busy computer. Without SLOW this is the ordinary `test`.
import { test as base } from '@playwright/test'

export const SLOW = !!process.env.SLOW

export const test = base.extend({
  page: async ({ page }, use, info) => {
    if (SLOW) {
      info.setTimeout(info.timeout * 4)
      await page.addInitScript((start) => {
        let n = start
        const real = window.fetch.bind(window)
        window.fetch = async (...args) => {
          const answer = await real(...args)
          const url = args[0] instanceof Request ? args[0].url : String(args[0])
          if (url.includes('/api/')) {
            n = (n * 48271) % 2147483647
            await new Promise((done) => setTimeout(done, 200 + (n % 1000)))
          }
          return answer
        }
      }, 7 + info.title.length)
    }
    await use(page)
  },
})
