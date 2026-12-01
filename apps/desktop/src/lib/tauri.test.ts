import { getAppInfo } from './tauri'

describe('getAppInfo', () => {
  it('returns null outside the Tauri shell', async () => {
    await expect(getAppInfo()).resolves.toBeNull()
  })
})
