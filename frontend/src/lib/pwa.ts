import { apiOrigin } from "@/lib/api";

type ServiceWorkerRegistrar = {
  register(
    scriptURL: string,
    options?: RegistrationOptions,
  ): Promise<unknown>;
};

export function serviceWorkerScriptUrl(): string {
  return `/service-worker.js?apiOrigin=${encodeURIComponent(apiOrigin)}`;
}

export async function registerPwaServiceWorker(
  registrar?: ServiceWorkerRegistrar,
): Promise<boolean> {
  const serviceWorker =
    registrar ??
    (typeof navigator !== "undefined" && "serviceWorker" in navigator
      ? navigator.serviceWorker
      : undefined);
  if (!serviceWorker) {
    return false;
  }
  await serviceWorker.register(serviceWorkerScriptUrl(), { scope: "/" });
  return true;
}
