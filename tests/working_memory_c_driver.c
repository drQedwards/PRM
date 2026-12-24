#include "PMLL.h"

#include <string.h>

int main(void)
{
    memory_silo_t *silo = init_silo(4);
    const char *key = NULL;
    const char *content = NULL;
    int index = -1;
    int status;

    if (!silo) return 1;
    if (silo_set(silo, -1, "active-task", "inspect routing") != 0) return 2;

    status = silo_serve_working_memory(
        silo, "active-task", -1, &key, &content, &index);
    if (status != 1 || !key || strcmp(key, "active-task") != 0 ||
        !content || strcmp(content, "inspect routing") != 0 || index != 0)
        return 3;

    status = silo_serve_working_memory(
        silo, NULL, 0, &key, &content, &index);
    if (status != 1 || !content || index != 0) return 4;

    status = silo_serve_working_memory(
        silo, "missing", -1, &key, &content, &index);
    if (status != 0 || key || content || index != -1) return 5;

    status = silo_serve_working_memory(
        silo, NULL, -1, &key, &content, &index);
    if (status != -1) return 6;

    free_silo(silo);
    return 0;
}
