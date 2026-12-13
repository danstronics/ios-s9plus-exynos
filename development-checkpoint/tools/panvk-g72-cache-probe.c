#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <vulkan/vulkan.h>

#define CHECK(call) do { VkResult result = (call); if (result != VK_SUCCESS) { \
    fprintf(stderr, "%s: %d\n", #call, result); return 1; } } while (0)

static int load_shader(VkDevice device, const char *path, VkShaderModule *module)
{
    FILE *file = fopen(path, "rb");
    uint32_t code[1024];
    if (!file) return 1;
    size_t code_size = fread(code, 1, sizeof code, file);
    int complete = feof(file);
    fclose(file);
    if (!complete || !code_size || code_size % 4) return 1;
    VkShaderModuleCreateInfo info = {.sType=VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize=code_size, .pCode=code};
    CHECK(vkCreateShaderModule(device, &info, NULL, module));
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 4 && argc != 5) return 1;
    int warm = strcmp(argv[2], "warm") == 0;
    int cold = strcmp(argv[2], "cold") == 0;
    if (!warm && !cold && strcmp(argv[2], "write") != 0) return 1;
    FILE *file;
    int complete;

    VkApplicationInfo app = {.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion=VK_API_VERSION_1_1};
    VkInstanceCreateInfo create = {.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo=&app};
    VkInstance instance;
    CHECK(vkCreateInstance(&create, NULL, &instance));
    VkPhysicalDevice physical;
    uint32_t count=1;
    CHECK(vkEnumeratePhysicalDevices(instance, &count, &physical));
    if (count != 1) return 1;
    VkPhysicalDeviceProperties props;
    vkGetPhysicalDeviceProperties(physical, &props);
    printf("%s id=0x%x cache UUID ", props.deviceName, props.deviceID);
    for (unsigned i=0; i<VK_UUID_SIZE; i++) printf("%02x", props.pipelineCacheUUID[i]);
    puts("");
    if (!strstr(props.deviceName, "G72")) return 1;

    float priority=1.0f;
    VkDeviceQueueCreateInfo queue = {.sType=VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueCount=1, .pQueuePriorities=&priority};
    const char *extensions[] = {VK_EXT_PIPELINE_CREATION_CACHE_CONTROL_EXTENSION_NAME};
    VkPhysicalDevicePipelineCreationCacheControlFeatures control = {
        .sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PIPELINE_CREATION_CACHE_CONTROL_FEATURES,
        .pipelineCreationCacheControl=VK_TRUE,
    };
    VkDeviceCreateInfo logical = {.sType=VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .pNext=&control,
        .queueCreateInfoCount=1, .pQueueCreateInfos=&queue, .enabledExtensionCount=1, .ppEnabledExtensionNames=extensions};
    VkDevice device;
    CHECK(vkCreateDevice(physical, &logical, NULL, &device));
    VkPipelineCacheCreateInfo cache_info = {.sType=VK_STRUCTURE_TYPE_PIPELINE_CACHE_CREATE_INFO};
    unsigned char cache_bytes[65536];
    if (warm) {
        file = fopen(argv[3], "rb");
        if (!file) return 1;
        cache_info.initialDataSize = fread(cache_bytes, 1, sizeof cache_bytes, file);
        complete = feof(file);
        fclose(file);
        if (!complete || cache_info.initialDataSize <= sizeof(VkPipelineCacheHeaderVersionOne)) return 1;
        cache_info.pInitialData = cache_bytes;
    }
    VkPipelineCache cache;
    CHECK(vkCreatePipelineCache(device, &cache_info, NULL, &cache));
    VkShaderModule shader, fragment=VK_NULL_HANDLE;
    if (load_shader(device, argv[1], &shader)) return 1;
    VkPipelineLayoutCreateInfo layout_info = {.sType=VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    VkPipelineLayout layout;
    CHECK(vkCreatePipelineLayout(device, &layout_info, NULL, &layout));
    VkComputePipelineCreateInfo pipeline_info = {
        .sType=VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO, .layout=layout,
        .stage={.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage=VK_SHADER_STAGE_COMPUTE_BIT,
                .module=shader, .pName="main"},
    };
    VkPipeline pipeline=VK_NULL_HANDLE;
    VkRenderPass render_pass=VK_NULL_HANDLE;
    VkPipelineCreateFlags flags = (cold || warm) ? VK_PIPELINE_CREATE_FAIL_ON_PIPELINE_COMPILE_REQUIRED_BIT : 0;
    VkResult result;
    if (argc == 5) {
        if (load_shader(device, argv[4], &fragment)) return 1;
        VkAttachmentDescription color = {.format=VK_FORMAT_R8G8B8A8_UNORM, .samples=VK_SAMPLE_COUNT_1_BIT,
            .finalLayout=VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
        VkAttachmentReference ref = {.attachment=0, .layout=VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
        VkSubpassDescription subpass = {.pipelineBindPoint=VK_PIPELINE_BIND_POINT_GRAPHICS,
            .colorAttachmentCount=1, .pColorAttachments=&ref};
        VkRenderPassCreateInfo pass_info = {.sType=VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,
            .attachmentCount=1, .pAttachments=&color, .subpassCount=1, .pSubpasses=&subpass};
        CHECK(vkCreateRenderPass(device, &pass_info, NULL, &render_pass));
        VkPipelineShaderStageCreateInfo stages[] = {
            {.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage=VK_SHADER_STAGE_VERTEX_BIT,
             .module=shader, .pName="main"},
            {.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage=VK_SHADER_STAGE_FRAGMENT_BIT,
             .module=fragment, .pName="main"},
        };
        VkPipelineVertexInputStateCreateInfo inputs = {.sType=VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
        VkPipelineInputAssemblyStateCreateInfo assembly = {.sType=VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
            .topology=VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
        VkViewport viewport = {.width=16, .height=16, .maxDepth=1};
        VkRect2D scissor = {.extent={16,16}};
        VkPipelineViewportStateCreateInfo view = {.sType=VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO,
            .viewportCount=1, .pViewports=&viewport, .scissorCount=1, .pScissors=&scissor};
        VkPipelineRasterizationStateCreateInfo raster = {.sType=VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,
            .polygonMode=VK_POLYGON_MODE_FILL, .lineWidth=1};
        VkPipelineMultisampleStateCreateInfo samples = {.sType=VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
            .rasterizationSamples=VK_SAMPLE_COUNT_1_BIT};
        VkPipelineColorBlendAttachmentState blend = {.blendEnable=VK_TRUE,
            .srcColorBlendFactor=VK_BLEND_FACTOR_ONE, .dstColorBlendFactor=VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,
            .srcAlphaBlendFactor=VK_BLEND_FACTOR_ONE, .dstAlphaBlendFactor=VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,
            .colorWriteMask=VK_COLOR_COMPONENT_R_BIT|VK_COLOR_COMPONENT_G_BIT|VK_COLOR_COMPONENT_B_BIT|VK_COLOR_COMPONENT_A_BIT};
        VkPipelineColorBlendStateCreateInfo colors = {.sType=VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,
            .attachmentCount=1, .pAttachments=&blend};
        VkGraphicsPipelineCreateInfo graphics = {.sType=VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,
            .flags=flags, .stageCount=2, .pStages=stages, .pVertexInputState=&inputs,
            .pInputAssemblyState=&assembly, .pViewportState=&view, .pRasterizationState=&raster,
            .pMultisampleState=&samples, .pColorBlendState=&colors, .layout=layout, .renderPass=render_pass};
        result = vkCreateGraphicsPipelines(device, cache, 1, &graphics, NULL, &pipeline);
    } else {
        pipeline_info.flags = flags;
        result = vkCreateComputePipelines(device, cache, 1, &pipeline_info, NULL, &pipeline);
    }
    if (cold) {
        printf("Cold pipeline result = %d (expected %d)\n", result, VK_PIPELINE_COMPILE_REQUIRED);
        return result != VK_PIPELINE_COMPILE_REQUIRED;
    }
    if (result != VK_SUCCESS) {
        fprintf(stderr, "pipeline creation failed: %d\n", result);
        return 1;
    }
    size_t size=0;
    CHECK(vkGetPipelineCacheData(device, cache, &size, NULL));
    printf("Pipeline cache size = %zu bytes\n", size);
    if (!warm) {
        if (size > sizeof cache_bytes) return 1;
        CHECK(vkGetPipelineCacheData(device, cache, &size, cache_bytes));
        file = fopen(argv[3], "wb");
        if (!file) return 1;
        size_t written = fwrite(cache_bytes, 1, size, file);
        if (fclose(file) != 0 || written != size) return 1;
    }
    vkDestroyPipeline(device, pipeline, NULL);
    if (render_pass) vkDestroyRenderPass(device, render_pass, NULL);
    if (fragment) vkDestroyShaderModule(device, fragment, NULL);
    vkDestroyPipelineLayout(device, layout, NULL);
    vkDestroyShaderModule(device, shader, NULL);
    vkDestroyPipelineCache(device, cache, NULL);
    vkDestroyDevice(device, NULL);
    vkDestroyInstance(instance, NULL);
    return size > sizeof(VkPipelineCacheHeaderVersionOne) ? 0 : 1;
}
