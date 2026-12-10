import { Feed } from "@/components/Feed";

export const revalidate = 30;

export default function Home() {
  return <Feed section="top" />;
}
