import { apiFetch, notifyUnauthorized, refreshSession } from "@/lib/api";

export class GraphQLError extends Error {
  code: string;
  details: unknown;

  constructor(message: string, code = "graphql_error", details: unknown = null) {
    super(message);
    this.name = "GraphQLError";
    this.code = code;
    this.details = details;
  }
}

type GraphQLPayload<T> = {
  data?: T;
  errors?: { message: string; extensions?: { code?: string; [key: string]: unknown } }[];
};

export async function gql<T>(
  query: string,
  variables: Record<string, unknown> = {},
  retry = true,
): Promise<T> {
  const response = await apiFetch(
    "/graphql",
    {
      method: "POST",
      body: JSON.stringify({ query, variables }),
    },
    { retryOnUnauthorized: false },
  );

  if (response.status === 401 && retry) {
    const session = await refreshSession();
    if (session) return gql<T>(query, variables, false);
    notifyUnauthorized();
  }

  const payload = (await response.json().catch(() => null)) as GraphQLPayload<T> | null;
  if (!payload) {
    throw new GraphQLError(
      response.ok ? "The server returned an empty response." : "The request failed.",
      "http_error",
    );
  }
  if (payload.errors?.length) {
    const error = payload.errors[0];
    const code = error.extensions?.code ?? "graphql_error";
    if (code === "unauthorized" && retry) {
      const session = await refreshSession();
      if (session) return gql<T>(query, variables, false);
      notifyUnauthorized();
    }
    throw new GraphQLError(error.message, code, error.extensions ?? null);
  }
  if (!response.ok || payload.data === undefined) {
    throw new GraphQLError("The server returned an invalid response.", "http_error");
  }
  return payload.data;
}
