/** @type {import('next').NextConfig} */
const nextConfig = {
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: "http://localhost:8082/api/v1/:path*",
      },
      {
        source: "/storage/:path*",
        destination: "http://localhost:8082/storage/:path*",
      },
    ];
  },
};
module.exports = nextConfig;
