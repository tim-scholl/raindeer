import { DocumentDetail } from "./document-detail";

export default async function Page({ params }: PageProps<"/documents/[id]">) {
  const { id } = await params;
  return <DocumentDetail id={id} />;
}
