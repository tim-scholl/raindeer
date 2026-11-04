import { Draft } from "./draft";

export default async function Page({ params }: PageProps<"/drafts/[id]">) {
  const { id } = await params;
  return <Draft id={id} />;
}
