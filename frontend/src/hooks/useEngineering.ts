import { useQuery } from "@tanstack/react-query";

import { configApi, type Discipline, type DocType, type PackageCfg, type StatusCfg } from "../api/engineering";
import { projectCompaniesApi } from "../api/resources";

/** Project configuration used by filters and forms (small lists, cached per project). */
export function useEngConfig(pid: string | undefined) {
  const on = !!pid;
  const id = pid ?? "";
  const disciplines = useQuery({ queryKey: ["cfg", id, "disciplines"], queryFn: () => configApi.list<Discipline>(id, "disciplines"), enabled: on });
  const types = useQuery({ queryKey: ["cfg", id, "document-types"], queryFn: () => configApi.list<DocType>(id, "document-types"), enabled: on });
  const statuses = useQuery({ queryKey: ["cfg", id, "statuses"], queryFn: () => configApi.list<StatusCfg>(id, "statuses"), enabled: on });
  const packages = useQuery({ queryKey: ["cfg", id, "packages"], queryFn: () => configApi.list<PackageCfg>(id, "packages"), enabled: on });
  const companies = useQuery({ queryKey: ["project-companies", id], queryFn: () => projectCompaniesApi.list(id), enabled: on });
  return {
    disciplines: disciplines.data ?? [], types: types.data ?? [], statuses: statuses.data ?? [], packages: packages.data ?? [],
    companies: companies.data ?? [], loading: disciplines.isLoading || types.isLoading || statuses.isLoading,
  };
}
