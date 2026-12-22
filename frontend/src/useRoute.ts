import { useEffect, useState } from "react";

/** The address after '#', so refresh, bookmarks and the back button work. */
export type Route =
  | { page: "home" }
  | { page: "repository"; id: number }
  | { page: "chat"; id: number };

export const repositoryLink = (id: number) => `#/repositories/${id}`;
export const chatLink = (id: number) => `#/chats/${id}`;

function read(): Route {
  const match = /^#\/(repositories|chats)\/(\d+)$/.exec(window.location.hash);
  if (!match) return { page: "home" };
  return { page: match[1] === "chats" ? "chat" : "repository", id: Number(match[2]) };
}

/** 'visit' goes up on every navigation, even to the same kind of page. */
export function useRoute(): Route & { visit: number } {
  const [route, setRoute] = useState(() => ({ ...read(), visit: 0 }));
  useEffect(() => {
    const update = () => setRoute((old) => ({ ...read(), visit: old.visit + 1 }));
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return route;
}
