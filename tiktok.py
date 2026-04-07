from TikTokApi import TikTokApi
import asyncio

async def main():
    async with TikTokApi() as api:

        await api.create_sessions(
            num_sessions=1,
            sleep_after=5,
            browser="chromium",
            headless=True,

            # 🔥 IMPORTANT FIXES
            browser_args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-blink-features=AutomationControlled"
            ],

            # ⏱️ timeout increase (VERY IMPORTANT)
            timeout=60000,

            # 🌐 Proxy (OPTIONAL but recommended)
            # proxy="http://username:password@host:port",

            # 🍪 ms_token (optional but improves success)
            ms_tokens=["your_ms_token"]
        )

        video = api.video(
            url="https://vt.tiktok.com/ZSHP8XH1V/"
        )

        info = await video.info()
        print(info)


if __name__ == "__main__":
    asyncio.run(main())