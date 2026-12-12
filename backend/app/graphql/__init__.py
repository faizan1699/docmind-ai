"""GraphQL layer (Strawberry).

DocMind AI uses a deliberate hybrid API:

* **GraphQL** for queries and mutations over application data.
* **REST** for authentication cookies, multipart PDF uploads and SSE chat
  streaming, where GraphQL adds complexity without benefit.

Resolvers stay thin and delegate to services/repositories, exactly like REST
routes. Ownership is enforced in the service layer, never in resolvers alone.
"""
