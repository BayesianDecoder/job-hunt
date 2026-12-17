/** A fully static site: every page is plain HTML + JS, and all data comes from Supabase in the browser. */
const nextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
};

export default nextConfig;
