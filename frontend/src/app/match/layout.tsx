import { auth } from "@clerk/nextjs/server";

export default async function MatchLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  await auth.protect();
  return children;
}
