import BoltConnectionTool from './BoltConnectionTool';
import type { ToolProps } from '../../useToolState';

export default function FinPlateTool(props: ToolProps) {
  return <BoltConnectionTool {...props} connType="Fin plate" />;
}
