# Aangan on Azure App Service

This container serves the same web interface and browser demo as the current static deployment. The clinic PC keeps the authoritative register. The browser unlocks the clinic's encrypted Google Drive mirror and sends locked notes back through the existing outbox. Azure serves application files and has no clinic database, recovery key, or Drive credential.

Build from the repository root with `docker build -f deploy/azure/Dockerfile -t aangan-web .`. Run it locally with `docker run --rm -p 3000:80 aangan-web` and open `/demo/`. Use `doctor` and `demo` to try the sample clinic. `/healthz` returns a simple readiness response. The browser service worker answers clinic API calls from the unlocked copy. Direct requests to `/api/` return 404 on the hosting server.

The Azure App Service can run the image on port 80 under a separate Aangan app. On an Azure staging hostname, `/` opens the invented clinic demo. Keep `clinic.abhilekh.org` for the clinic interface at cutover so the enrolled browsers keep the same origin, service worker storage, and Google OAuth origin. Check a sample clinic and an authorized encrypted mirror before moving the production hostname. Keep the current Cloudflare deployment available during the cutover.

The clinic records stay at the clinic. The existing mirror continues to use the clinic's Google Drive. Confirm the Azure deployment access and the privacy and legal review for Nepal before moving real clinic traffic.
