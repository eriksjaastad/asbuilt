// GA4 and Microsoft Clarity for meetyourcode.com's home, blog and privacy pages only; /try/ never loads this.
// Each tag loads only once its ID is set (SITE-STATS.md: Erik creates the properties and sends the IDs).
const GA4_MEASUREMENT_ID = "";
const CLARITY_PROJECT_ID = "";

if (/^G-[A-Z0-9]+$/.test(GA4_MEASUREMENT_ID)) {
  window.dataLayer = window.dataLayer || [];
  window.gtag = function gtag() { window.dataLayer.push(arguments); };
  window.gtag("js", new Date());
  window.gtag("config", GA4_MEASUREMENT_ID);
  const tag = document.createElement("script");
  tag.async = true;
  tag.src = `https://www.googletagmanager.com/gtag/js?id=${GA4_MEASUREMENT_ID}`;
  document.head.appendChild(tag);
}

if (/^[a-z0-9]+$/.test(CLARITY_PROJECT_ID)) {
  window.clarity = window.clarity || function clarity() { (window.clarity.q = window.clarity.q || []).push(arguments); };
  const tag = document.createElement("script");
  tag.async = true;
  tag.src = `https://www.clarity.ms/tag/${CLARITY_PROJECT_ID}`;
  document.head.appendChild(tag);
}
